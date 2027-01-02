"""Kiểm thử hồi quy cho Windows native C++, đóng gói đa nền tảng, CI/CD, AltStore và trang tĩnh."""

from __future__ import annotations

import ast
import importlib.util
import json
import plistlib
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _desktop_version() -> str:
    init_py = REPO / "src" / "teleport" / "__init__.py"
    tree = ast.parse(init_py.read_text(encoding="utf-8"), filename=str(init_py))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            return node.value.value
    raise AssertionError("Không tìm thấy __version__")


# ---- BUG-C16 & BUG-H22(1): Windows Share Target Host ----


def test_share_host_uses_mta_no_await_quote_arg_and_safe_cleanup() -> None:
    cmake = (REPO / "packaging" / "windows" / "share_host" / "CMakeLists.txt").read_text(encoding="utf-8")
    assert "CMAKE_CXX_STANDARD 20" in cmake
    assert "/await" not in cmake, "Không dùng /await cùng /std:c++20 trên MSVC"

    cpp = (REPO / "packaging" / "windows" / "share_host" / "TeleportShareHost.cpp").read_text(
        encoding="utf-8"
    )
    assert "winrt::apartment_type::multi_threaded" in cpp
    assert "winrt::apartment_type::single_threaded" not in cpp
    assert "QuoteArg(" in cpp
    assert "QuoteArg(exe)" in cpp
    assert "QuoteArg(manifest)" in cpp
    assert "TempCleanupGuard" in cpp
    assert "WaitForManifestConsumed" in cpp
    assert "CopyAsync(" in cpp
    assert "wchar_t tempDir[MAX_PATH]" not in cpp
    assert "wchar_t tempFile[MAX_PATH]" not in cpp
    # Chỉ gọi ReportCompleted sau nhánh LaunchTeleportWithList thành công
    launch_idx = cpp.index("LaunchTeleportWithList(paths)")
    completed_idx = cpp.index("op.ReportCompleted()")
    assert completed_idx > launch_idx


# ---- BUG-M17: Windows Shell Extension C++ ----


def test_shell_ext_cleans_manifest_on_launch_failure_and_avoids_fixed_max_path() -> None:
    cpp = (REPO / "packaging" / "windows" / "shell_ext" / "TeleportShellExt.cpp").read_text(encoding="utf-8")
    assert "wchar_t tempDir[MAX_PATH]" not in cpp
    assert "wchar_t tempFile[MAX_PATH]" not in cpp
    assert "GetTempPathW(0, nullptr)" in cpp
    assert "kMaxCommandLineChars" in cpp
    # Khi CreateProcessW thất bại phải xóa manifest tạm
    assert re.search(
        r"else\s+if\s*\(\s*!manifest\.empty\(\)\s*\)\s*\{\s*DeleteFileW\(manifest\.c_str\(\)\);", cpp
    )


# ---- BUG-H22(3) & BUG-M17: F-Droid & Obtainium ----


def test_obtainium_regex_matches_android_release_titles_and_tags() -> None:
    raw = json.loads((REPO / "packaging" / "fdroid" / "obtainium.json").read_text(encoding="utf-8"))
    settings = json.loads(raw["additionalSettings"])
    title_re = re.compile(settings["filterReleaseTitlesByRegEx"])
    ver_re = re.compile(settings["versionExtractionRegEx"])

    assert title_re.search("ZCL Teleport Android v2.6.1") is not None
    assert title_re.search("Android v2.6.1") is not None
    assert title_re.search("android-v2.6.1") is not None
    assert title_re.search("Teleport v1.18.1") is None
    assert title_re.search("ZCL Teleport iOS v1.2.0 (Unsigned IPA)") is None
    assert title_re.search("ZCL Teleport (Bản mới nhất)") is None

    m_tag = ver_re.search("android-v2.6.1")
    m_title = ver_re.search("ZCL Teleport Android v2.6.1")
    assert m_tag is not None and m_tag.group(1) == "2.6.1"
    assert m_title is not None and m_title.group(1) == "2.6.1"


def test_fdroid_recipe_changelog_points_to_existing_file() -> None:
    recipe = (REPO / "packaging" / "fdroid" / "io.github.tungkernel.teleport.yml").read_text(encoding="utf-8")
    m = re.search(r"^Changelog:\s*(\S+)$", recipe, re.M)
    assert m is not None
    url = m.group(1)
    assert url.endswith("/blob/HEAD/docs/community/CHANGELOG.md"), url
    assert (REPO / "docs" / "community" / "CHANGELOG.md").is_file()


# ---- BUG-H22(4): Linux AppImage, macOS DMG, Flatpak & third_party Unix export ----


def test_appimage_and_dmg_scripts_use_shared_gui_spec_and_lf_line_endings() -> None:
    for rel in ("packaging/linux/build-appimage.sh", "packaging/macos/build-dmg.sh"):
        raw_bytes = (REPO / rel).read_bytes()
        assert b"\r\n" not in raw_bytes, f"{rel} không được chứa CRLF"
        text = raw_bytes.decode("utf-8")
        assert "packaging/pyinstaller/teleport-gui.spec" in text
        assert "_internal/zeroconf/__init__.py" in text
        assert "THIRD-PARTY-NOTICES.txt" in text
        assert "SOURCE.txt" in text
        assert "LGPL-3.0-only.txt" in text

    appimage_text = (REPO / "packaging" / "linux" / "build-appimage.sh").read_text(encoding="utf-8")
    assert "'${APP_DIR}'" not in appimage_text, "Không nhúng ${APP_DIR} thiếu ngoặc kép trong lệnh python -c"


def test_flatpak_manifest_installs_full_third_party_licenses_and_source() -> None:
    manifest = (REPO / "packaging" / "flatpak" / "io.github.nhacongdong.teleport.yml").read_text(
        encoding="utf-8"
    )
    assert "packaging/pyinstaller/third_party.py" in manifest
    assert "write-unix-licenses" in manifest
    assert "/app/share/licenses/io.github.nhacongdong.teleport/THIRD-PARTY-NOTICES.txt" in manifest
    assert "/app/share/licenses/io.github.nhacongdong.teleport/SOURCE.txt" in manifest
    assert "/app/share/licenses/io.github.nhacongdong.teleport/licenses/LGPL-3.0-only.txt" in manifest


def test_third_party_write_unix_outputs_generates_complete_notices_and_licenses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    tp_path = REPO / "packaging" / "pyinstaller" / "third_party.py"
    mod_name = "_test_third_party_unix"
    spec = importlib.util.spec_from_file_location(mod_name, tp_path)
    assert spec is not None and spec.loader is not None
    tp = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = tp
    try:
        spec.loader.exec_module(tp)
    finally:
        sys.modules.pop(mod_name, None)

    # CI `gui` không ghim `-c packaging/pyinstaller/constraints.txt`, nên `cryptography` cài từ PyPI
    # có thể mang phiên bản crate SBOM mới hơn bảng `SBOM_NOTICE_TEXTS`. Dùng đúng tập SBOM đã ghim
    # để vẫn kiểm toàn bộ luồng xuất `THIRD-PARTY-NOTICES.txt`, `SOURCE.txt` và `licenses/`.
    pinned_sbom_by_pkg: dict[str, list[tuple[str, str, str, tuple[str, ...]]]] = {}
    for pkg_key, comp_name, comp_ver in sorted(tp.SBOM_NOTICE_TEXTS):
        pinned_sbom_by_pkg.setdefault(pkg_key, []).append((comp_name, comp_ver, "MIT", ()))
    monkeypatch.setattr(
        tp,
        "_sbom_components",
        lambda dist: pinned_sbom_by_pkg.get(tp._normalize(dist.name), []),
    )

    out_dir = tmp_path / "unix-out"
    tp.write_unix_outputs(
        dist_dir=out_dir,
        repo_dir=REPO,
        app_version=_desktop_version(),
        platform_label="Linux Flatpak",
        include_pyinstaller=False,
    )
    assert (out_dir / "LICENSE").is_file()
    assert (out_dir / "SOURCE.txt").is_file()
    assert (out_dir / "THIRD-PARTY-NOTICES.txt").is_file()
    assert (out_dir / "licenses" / "LGPL-3.0-only.txt").is_file()
    assert (out_dir / "licenses" / "fluentui-system-icons-LICENSE").is_file()
    assert (out_dir / "licenses" / "bricolage-grotesque-OFL.txt").is_file()

    notices = (out_dir / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in notices
    assert "LicenseRef-Qt-Commercial" not in notices
    assert "Fluent UI System Icons" in notices
    assert "Bricolage Grotesque" in notices

    source = (out_dir / "SOURCE.txt").read_text(encoding="utf-8")
    assert "zeroconf" in source
    assert "qtbase-everywhere-src-" in source


# ---- BUG-H22(5): macOS Info.plist.in ----


def test_macos_info_plist_valid_has_local_network_bonjour_and_no_broken_nsservices() -> None:
    raw = (REPO / "packaging" / "macos" / "Info.plist.in").read_text(encoding="utf-8")
    rendered = raw.replace("@APP_VERSION@", _desktop_version()).encode("utf-8")
    data = plistlib.loads(rendered)

    assert "NSServices" not in data, (
        "Chưa có NSServicesProvider trong PySide6 nên không khai báo NSServices giả"
    )
    assert "CFBundleDocumentTypes" in data
    assert data.get("NSLocalNetworkUsageDescription", "").strip()
    assert "_teleport._tcp" in data.get("NSBonjourServices", [])


# ---- BUG-H23: AltStore source metadata parity with iOS plist & entitlements ----


def test_altstore_source_matches_ios_entitlements_and_privacy_descriptions() -> None:
    altstore = json.loads((REPO / "site" / "altstore-source.json").read_text(encoding="utf-8"))
    app = altstore["apps"][0]
    perms = app["appPermissions"]

    entitlements = plistlib.loads((REPO / "ios" / "App" / "ZCLTeleport.entitlements").read_bytes())
    for key in entitlements:
        assert key in perms["entitlements"], f"altstore-source.json thiếu entitlement {key}"

    ios_plist = plistlib.loads((REPO / "ios" / "App" / "Info.plist").read_bytes())
    for privacy_key in (
        "NSLocalNetworkUsageDescription",
        "NSCameraUsageDescription",
        "NSPhotoLibraryAddUsageDescription",
    ):
        assert privacy_key in perms["privacy"], f"altstore-source.json thiếu quyền {privacy_key}"
        assert perms["privacy"][privacy_key] == ios_plist[privacy_key]


# ---- BUG-H22(6) & BUG-M17: CI/CD workflows ----


def test_workflows_security_and_consistency_guards() -> None:
    ci_yml = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "python tools/verify_vectors.py --check" in ci_yml
    assert 'fnmatch.fnmatch(f, "ios/*")' in ci_yml

    nightly_yml = (REPO / ".github" / "workflows" / "nightly-release.yml").read_text(encoding="utf-8")
    top_before_jobs = nightly_yml.split("\njobs:", 1)[0]
    assert "contents: read" in top_before_jobs
    assert "contents: write" not in top_before_jobs
    assert "contents: write" in nightly_yml.split("\njobs:", 1)[1]

    release_yml = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "https://x-access-token:" not in release_yml
    assert ".extraHeader" in release_yml

    release_ios_yml = (REPO / ".github" / "workflows" / "release-ios.yml").read_text(encoding="utf-8")
    assert "size_bytes = ipa.stat().st_size" in release_ios_yml
    assert "site/altstore-source.json" in release_ios_yml
    assert "git push origin main" in release_ios_yml

    build_gui_yml = (REPO / ".github" / "workflows" / "build-gui.yml").read_text(encoding="utf-8")
    assert "packaging/windows/shell_ext" in build_gui_yml
    assert "packaging/windows/share_host" in build_gui_yml
    assert "packaging/msix/build_msix.py" in build_gui_yml

    # Mọi GitHub Action bên ngoài trong toàn bộ workflow phải ghim commit SHA 40 ký tự hex.
    for wf in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        for lineno, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
            match = re.search(r"^\s*-?\s*uses:\s+(\S+)", line)
            if not match:
                continue
            ref = match.group(1)
            if ref.startswith("./"):
                continue
            assert re.search(r"@[0-9a-f]{40}$", ref), f"{wf.name}:{lineno} chưa ghim commit SHA: {ref}"


# ---- BUG-L10: site/ fallback version, iOS AltStore links, README accuracy ----


def test_site_has_current_fallback_ios_download_and_accurate_readme() -> None:
    desktop_ver = _desktop_version()
    index_html = (REPO / "site" / "index.html").read_text(encoding="utf-8")
    assert "v1.14.2" not in index_html
    assert f"ZCL Teleport · Desktop v{desktop_ver}" in index_html
    assert "altstore-source.json" in index_html
    assert "cardIos" in index_html

    readme = (REPO / "site" / "README.md").read_text(encoding="utf-8")
    assert "Sáng/Tối" not in readme
    assert "altstore-source.json" in readme
