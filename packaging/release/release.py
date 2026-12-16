"""Các bước kiểm và chuẩn bị của workflow phát hành `.github/workflows/release.yml`.

Chạy từ gốc repo, chỉ cần thư viện chuẩn của Python (không cài gói, không import `teleport`):

    python packaging/release/release.py info          # version=, tag=, prerelease= (cho GITHUB_OUTPUT)
    python packaging/release/release.py check-tag v0.1.0-alpha   # dừng nếu tag không khớp __version__
    python packaging/release/release.py notes v0.1.0-alpha --out notes.md [--allow-missing]
    python packaging/release/release.py android-notes android-v2.3.0 --out notes.md [--allow-missing]
    python packaging/release/release.py fetch-sources --out sources/
    python packaging/release/release.py update-manifests v1.8.1 --checksums SHA256SUMS.txt --out manifests/

- Phiên bản chỉ lấy từ `__version__` trong `src/teleport/__init__.py` (đọc bằng `ast`). Luật hai dạng số
  (tag SemVer `v0.1.0-alpha` ↔ PEP 440 `0.1.0a0`, beta `-beta` ↔ `b0`, bản thường bằng nhau) ở
  `docs/community/CONTRIBUTING.md`, mục “Phát hành”; dạng nào ngoài luật đó (rc, a1, dev, post, local)
  đều bị từ chối.
- `notes`: nội dung Release là mục `## [<số SemVer>] - YYYY-MM-DD` của `docs/community/CHANGELOG.md`,
  cộng các dòng cố định ở `FIXED_NOTES`. Không có mục đó thì dừng (`--allow-missing` chỉ dành cho chạy khô).
- `fetch-sources`: tải sdist của thư viện LGPL (`LGPL_SDISTS` trong `packaging/pyinstaller/third_party.py`)
  từ PyPI, kiểm SHA-256 và kiểm phiên bản trùng bản ghim trong `constraints.txt`.

Lỗi thì in lý do ra stderr và thoát mã 1.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import os
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "packaging" / "pyinstaller"))
import third_party  # noqa: E402  (chỉ dùng thư viện chuẩn)

INIT = REPO / "src" / "teleport" / "__init__.py"
_CHANGELOG_COMMUNITY = REPO / "docs" / "community" / "CHANGELOG.md"
CHANGELOG = _CHANGELOG_COMMUNITY if _CHANGELOG_COMMUNITY.exists() else (REPO / "docs" / "CHANGELOG.md")
CONSTRAINTS = REPO / "packaging" / "pyinstaller" / "constraints.txt"
WINGET_DIR = REPO / "packaging" / "winget"
HOMEBREW_CASK = REPO / "packaging" / "homebrew" / "zcl-teleport.rb"
_REPO_SLUG = "Nha-Cong-Dong/zero-cloud-lan-teleport"
_SHA256_RE = re.compile(r"[0-9A-Fa-f]{64}")
_CHECKSUM_LINE_RE = re.compile(r"^([0-9A-Fa-f]{64}) [ *](.+)$")
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

_PEP440 = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:(a|b)0)?")
_ANDROID_TAG = re.compile(
    r"android-v((0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(alpha|beta|rc[0-9]+))?)"
)
_PRE_TAG = {"a": "-alpha", "b": "-beta"}
# Giới hạn độ dài nội dung một GitHub Release (ký tự).
_BODY_LIMIT = 125_000

# Các dòng cố định cuối nội dung Release (Markdown, mỗi phần tử một dòng).
FIXED_NOTES = "\n".join(
    (
        "---",
        "",
        "**Trước khi tải và chạy**",
        "",
        "- {kind} Hỗ trợ đa nền tảng: Windows 10/11 64-bit (bộ cài `{setup}`, bản zip giao diện và CLI),"
        " Linux x86_64 (AppImage chạy ngay), và macOS (tệp .dmg).",
        "- Bản Windows **chưa ký mã**: Windows SmartScreen có thể hiện “Windows protected your PC”. Bấm"
        " “More info” → “Run anyway”.",
        "- Dùng bản zip giao diện (`teleport-gui-…`) thì đọc `DOC-TRUOC.txt` trong thư mục giải nén"
        " trước khi chạy (chỗ giải nén, tường lửa, hồ sơ mạng Private).",
        "- Kiểm file tải về bằng `SHA256SUMS.txt`: dùng `Get-FileHash` (PowerShell) hoặc `sha256sum`"
        " (Linux/macOS) rồi so với dòng cùng tên.",
        "- Giấy phép: Teleport theo GPL-3.0-or-later; giấy phép các thành phần đi kèm ở"
        " `THIRD-PARTY-NOTICES.txt`, nơi lấy mã nguồn ở `SOURCE.txt` (cả hai nằm cạnh file exe, trong"
        " bản zip lẫn thư mục cài). Mã nguồn thư viện LGPL đóng kèm: {sources}.",
        "- Ủng hộ dự án: ZCL Teleport miễn phí, mã nguồn mở và không thu thập dữ liệu. Nếu ứng dụng"
        " hữu ích, bạn có thể ủng hộ tự nguyện tại https://github.com/sponsors/tungkernel hoặc"
        " https://tungkernel.github.io/#apps/teleport.",
        "",
    )
)

SIGNED_FIXED_NOTES = "\n".join(
    (
        "---",
        "",
        "**Trước khi tải và chạy**",
        "",
        "- {kind} Hỗ trợ đa nền tảng: Windows 10/11 64-bit (bộ cài `{setup}`, bản zip giao diện và CLI),"
        " Linux x86_64 (AppImage chạy ngay), và macOS (tệp .dmg).",
        "- Bản Windows **đã ký mã số** qua chương trình ký mã miễn phí cho phần mềm nguồn mở"
        " (SignPath.io / SignPath Foundation), kèm kiểm tra toàn vẹn qua `SHA256SUMS.txt`.",
        "- Dùng bản zip giao diện (`teleport-gui-…`) thì đọc `DOC-TRUOC.txt` trong thư mục giải nén"
        " trước khi chạy (chỗ giải nén, tường lửa, hồ sơ mạng Private).",
        "- Kiểm file tải về bằng `SHA256SUMS.txt`: dùng `Get-FileHash` (PowerShell) hoặc `sha256sum`"
        " (Linux/macOS) rồi so với dòng cùng tên.",
        "- Giấy phép: Teleport theo GPL-3.0-or-later; giấy phép các thành phần đi kèm ở"
        " `THIRD-PARTY-NOTICES.txt`, nơi lấy mã nguồn ở `SOURCE.txt` (cả hai nằm cạnh file exe, trong"
        " bản zip lẫn thư mục cài). Mã nguồn thư viện LGPL đóng kèm: {sources}.",
        "- Ủng hộ dự án: ZCL Teleport miễn phí, mã nguồn mở và không thu thập dữ liệu. Nếu ứng dụng"
        " hữu ích, bạn có thể ủng hộ tự nguyện tại https://github.com/sponsors/tungkernel hoặc"
        " https://tungkernel.github.io/#apps/teleport.",
        "",
    )
)

ANDROID_FIXED_NOTES = "\n".join(
    (
        "---",
        "",
        "**Trước khi tải và cài đặt (Android 10+)**",
        "",
        "- {kind} Tệp cài đặt: `{apk}` (đã ký bằng khóa phát hành chính thức,"
        " không phụ thuộc Google Play Services).",
        "- Kiểm tra toàn vẹn bằng `SHA256SUMS.txt`: dùng `sha256sum -c SHA256SUMS.txt` (Linux/macOS)"
        " hoặc `Get-FileHash` (PowerShell) trước khi cài.",
        "- Cài đè trực tiếp lên bản cũ để giữ nguyên danh sách máy tin cậy và lịch sử trò chuyện.",
        "- Giấy phép: ZCL Teleport theo `GPL-3.0-or-later`, miễn phí, mã nguồn mở"
        " và không gửi dữ liệu ra đám mây.",
        "- Ủng hộ dự án: https://github.com/sponsors/tungkernel hoặc"
        " https://tungkernel.github.io/#apps/teleport.",
        "",
    )
)


class ReleaseError(Exception):
    """Điều kiện phát hành không đạt; workflow phải dừng."""


def app_version() -> str:
    """`__version__` trong src/teleport/__init__.py, đọc bằng ast (không chạy mã của app)."""
    tree = ast.parse(INIT.read_text(encoding="utf-8"), filename=str(INIT))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            return node.value.value
    raise ReleaseError(f"không thấy __version__ dạng chuỗi trong {INIT}")


def tag_for_version(version: str) -> str:
    """Tag SemVer ứng với `version` (PEP 440) theo luật hai dạng số; ngoài luật thì `ReleaseError`."""
    match = _PEP440.fullmatch(version)
    if match is None:
        raise ReleaseError(
            f"__version__ {version!r} không thuộc dạng phát hành được: X.Y.Z, X.Y.Za0 hay X.Y.Zb0"
            " (docs/CONTRIBUTING.md, Phát hành)"
        )
    major, minor, patch, pre = match.groups()
    return f"v{major}.{minor}.{patch}{_PRE_TAG.get(pre, '')}"


def is_prerelease(version: str) -> bool:
    """Bản alpha/beta là GitHub pre-release; bản thường (từ v1.0.0) là Release thường."""
    match = _PEP440.fullmatch(version)
    if match is None:
        tag_for_version(version)  # nêu lý do
        raise AssertionError("không tới được")
    return match.group(4) is not None


def check_tag(tag: str, version: str) -> None:
    expected = tag_for_version(version)
    if tag != expected:
        raise ReleaseError(f"tag {tag!r} không khớp __version__ {version!r} (cần tag {expected!r})")


def changelog_section(tag: str, text: str) -> str | None:
    """Thân mục `## [<tag bỏ v>] - YYYY-MM-DD` của CHANGELOG (tới tiêu đề `## ` kế tiếp), hoặc None."""
    title = re.compile(rf"^## \[{re.escape(tag.removeprefix('v'))}\] - \d{{4}}-\d{{2}}-\d{{2}}\s*$")
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if title.match(line):
            body: list[str] = []
            for nxt in lines[i + 1 :]:
                if nxt.startswith("## "):
                    break
                body.append(nxt)
            section = "\n".join(body).strip()
            return section or None
    return None


def _env_is_signed() -> bool:
    return os.environ.get("TELEPORT_SIGNED", "").strip().lower() in ("1", "true", "yes")


def release_notes(
    tag: str,
    version: str,
    *,
    allow_missing: bool = False,
    signed: bool | None = None,
) -> str:
    section = changelog_section(tag, CHANGELOG.read_text(encoding="utf-8"))
    if section is None:
        if not allow_missing:
            raise ReleaseError(f"docs/CHANGELOG.md không có mục “## [{tag.removeprefix('v')}] - YYYY-MM-DD”")
        section = f"(Chạy khô: docs/CHANGELOG.md chưa có mục [{tag.removeprefix('v')}].)"
    kind = "Bản thử nghiệm (pre-release)." if is_prerelease(version) else "Bản phát hành."
    sources = ", ".join(
        f"`{third_party.sdist_filename(name, ver)}`"
        for name, (ver, _sha) in sorted(third_party.LGPL_SDISTS.items())
    )
    use_signed = _env_is_signed() if signed is None else signed
    template = SIGNED_FIXED_NOTES if use_signed else FIXED_NOTES
    body = f"{section}\n\n" + template.format(
        kind=kind, setup=f"teleport-setup-{version}-x64.exe", sources=sources
    )
    if len(body) > _BODY_LIMIT:
        raise ReleaseError(f"nội dung Release dài {len(body)} ký tự, vượt giới hạn {_BODY_LIMIT} của GitHub")
    return body


def android_release_notes(tag: str, *, allow_missing: bool = False) -> str:
    """Trích nội dung GitHub Release cho tag Android `android-vX.Y.Z` từ `CHANGELOG.md`."""
    match = _ANDROID_TAG.fullmatch(tag)
    if match is None:
        raise ReleaseError(f"tag Android không hợp lệ: {tag!r} (cần dạng android-vX.Y.Z)")
    version = match.group(1)
    is_pre = match.group(5) is not None
    section = changelog_section(tag, CHANGELOG.read_text(encoding="utf-8"))
    if section is None:
        if not allow_missing:
            raise ReleaseError(f"CHANGELOG.md không có mục “## [{tag}] - YYYY-MM-DD”")
        section = f"(Chạy khô: CHANGELOG.md chưa có mục [{tag}].)"
    kind = "Bản thử nghiệm Android (pre-release)." if is_pre else "Bản phát hành Android."
    body = f"{section}\n\n" + ANDROID_FIXED_NOTES.format(
        kind=kind,
        apk=f"zcl-teleport-android-{version}.apk",
    )
    if len(body) > _BODY_LIMIT:
        raise ReleaseError(f"nội dung Release dài {len(body)} ký tự, vượt giới hạn {_BODY_LIMIT} của GitHub")
    return body


def pinned_versions(text: str) -> dict[str, str]:
    """Bản ghim `tên==phiên bản` trong constraints.txt (tên đã chuẩn hóa)."""
    pins: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;]+)", line)
        if match:
            pins[re.sub(r"[-_.]+", "-", match.group(1)).lower()] = match.group(2)
    return pins


def fetch_sources(out: Path) -> list[Path]:
    """Tải sdist ở LGPL_SDISTS vào `out`, kiểm SHA-256 và bản ghim trong constraints.txt."""
    pins = pinned_versions(CONSTRAINTS.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, (version, sha256) in sorted(third_party.LGPL_SDISTS.items()):
        if pins.get(name) != version:
            raise ReleaseError(f"{name}: LGPL_SDISTS ghim {version}, constraints.txt ghim {pins.get(name)!r}")
        url = third_party.sdist_url(name, version)
        with urllib.request.urlopen(url, timeout=60) as resp:  # URL cố định của PyPI
            data = resp.read()
        got = hashlib.sha256(data).hexdigest()
        if got != sha256:
            raise ReleaseError(f"{name} {version}: SHA-256 của sdist là {got}, cần {sha256} ({url})")
        path = out / third_party.sdist_filename(name, version)
        path.write_bytes(data)
        print(f"{path.name}: {len(data)} B, SHA-256 {got}")
        written.append(path)
    return written


def _check_sha256(value: str, label: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ReleaseError(f"{label} phải gồm đúng 64 ký tự hex (nhận được {value!r})")
    return value


def _check_date(value: str) -> str:
    if not _DATE_RE.fullmatch(value):
        raise ReleaseError(f"ngày phát hành phải có dạng YYYY-MM-DD (nhận được {value!r})")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ReleaseError(f"ngày phát hành không hợp lệ: {value!r}") from exc
    return value


def _replace_once(text: str, pattern: str, repl_fn, label: str) -> str:
    updated, count = re.subn(pattern, repl_fn, text, flags=re.MULTILINE)
    if count != 1:
        raise ReleaseError(f"cần khớp đúng 1 dòng cho {label}, tìm thấy {count}")
    return updated


def parse_checksums(text: str) -> dict[str, str]:
    """Đọc nội dung `SHA256SUMS.txt` chuẩn `sha256sum` → `{tên_file: sha256_thường}`."""
    checksums: dict[str, str] = {}
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        match = _CHECKSUM_LINE_RE.fullmatch(line)
        if match is None:
            raise ReleaseError(f"SHA256SUMS.txt dòng {lineno} sai định dạng: {line!r}")
        digest, name = match.group(1).lower(), match.group(2)
        if not name or name.strip() != name:
            raise ReleaseError(f"SHA256SUMS.txt dòng {lineno} có tên file không hợp lệ: {name!r}")
        if name in checksums:
            raise ReleaseError(f"SHA256SUMS.txt trùng tên file: {name!r}")
        checksums[name] = digest
    if not checksums:
        raise ReleaseError("SHA256SUMS.txt rỗng")
    return checksums


def render_winget_manifests(
    version: str,
    tag: str,
    setup_sha256: str,
    release_date: str,
    *,
    winget_dir: Path | None = None,
) -> dict[str, str]:
    """Tạo nội dung 3 file manifest Winget cho `version` / `tag` từ mẫu hiện có."""
    check_tag(tag, version)
    sha_upper = _check_sha256(setup_sha256, "setup_sha256").upper()
    date_str = _check_date(release_date)
    src_dir = winget_dir or WINGET_DIR
    installer_url = (
        f"https://github.com/{_REPO_SLUG}/releases/download/{tag}/teleport-setup-{version}-x64.exe"
    )
    notes_url = f"https://github.com/{_REPO_SLUG}/releases/tag/{tag}"

    ver_name = "NhaCongDong.ZCLTeleport.yaml"
    inst_name = "NhaCongDong.ZCLTeleport.installer.yaml"
    loc_name = "NhaCongDong.ZCLTeleport.locale.en-US.yaml"

    ver_text = (src_dir / ver_name).read_text(encoding="utf-8")
    ver_text = _replace_once(
        ver_text,
        r"^PackageVersion:\s*.+$",
        lambda _m: f"PackageVersion: {version}",
        f"{ver_name} PackageVersion",
    )

    inst_text = (src_dir / inst_name).read_text(encoding="utf-8")
    inst_text = _replace_once(
        inst_text,
        r"^PackageVersion:\s*.+$",
        lambda _m: f"PackageVersion: {version}",
        f"{inst_name} PackageVersion",
    )
    inst_text = _replace_once(
        inst_text, r"^ReleaseDate:\s*.+$", lambda _m: f"ReleaseDate: {date_str}", f"{inst_name} ReleaseDate"
    )
    inst_text = _replace_once(
        inst_text,
        r"^(\s*InstallerUrl:\s*).+$",
        lambda m: f"{m.group(1)}{installer_url}",
        f"{inst_name} InstallerUrl",
    )
    inst_text = _replace_once(
        inst_text,
        r"^(\s*InstallerSha256:\s*).+$",
        lambda m: f"{m.group(1)}{sha_upper}",
        f"{inst_name} InstallerSha256",
    )

    loc_text = (src_dir / loc_name).read_text(encoding="utf-8")
    loc_text = _replace_once(
        loc_text,
        r"^PackageVersion:\s*.+$",
        lambda _m: f"PackageVersion: {version}",
        f"{loc_name} PackageVersion",
    )
    loc_text = _replace_once(
        loc_text,
        r"^ReleaseNotesUrl:\s*.+$",
        lambda _m: f"ReleaseNotesUrl: {notes_url}",
        f"{loc_name} ReleaseNotesUrl",
    )

    return {ver_name: ver_text, inst_name: inst_text, loc_name: loc_text}


def render_homebrew_cask(version: str, dmg_sha256: str, *, cask_path: Path | None = None) -> str:
    """Tạo nội dung Homebrew Cask `zcl-teleport.rb` cho `version` từ mẫu hiện có."""
    tag_for_version(version)
    sha_lower = _check_sha256(dmg_sha256, "dmg_sha256").lower()
    src_path = cask_path or HOMEBREW_CASK
    text = src_path.read_text(encoding="utf-8")
    text = _replace_once(
        text, r'^(\s*version\s+)"[^"]+"', lambda m: f'{m.group(1)}"{version}"', "zcl-teleport.rb version"
    )
    text = _replace_once(
        text, r'^(\s*sha256\s+)"[^"]+"', lambda m: f'{m.group(1)}"{sha_lower}"', "zcl-teleport.rb sha256"
    )
    return text


def update_manifests(
    tag: str,
    version: str,
    checksums_path: Path,
    out_dir: Path,
    *,
    release_date: str | None = None,
    winget_dir: Path | None = None,
    cask_path: Path | None = None,
) -> list[Path]:
    """Đọc `SHA256SUMS.txt` và ghi manifest Winget + Homebrew đã đồng bộ vào `out_dir`."""
    check_tag(tag, version)
    checksums = parse_checksums(checksums_path.read_text(encoding="utf-8"))
    setup_name = f"teleport-setup-{version}-x64.exe"
    dmg_name = f"Teleport-{version}-macOS.dmg"
    if setup_name not in checksums:
        raise ReleaseError(f"SHA256SUMS.txt thiếu bộ cài Windows {setup_name!r}")
    if dmg_name not in checksums:
        raise ReleaseError(f"SHA256SUMS.txt thiếu gói macOS {dmg_name!r}")

    date_str = datetime.now(UTC).strftime("%Y-%m-%d") if release_date is None else _check_date(release_date)
    winget_files = render_winget_manifests(
        version, tag, checksums[setup_name], date_str, winget_dir=winget_dir
    )
    cask_text = render_homebrew_cask(version, checksums[dmg_name], cask_path=cask_path)

    written: list[Path] = []
    out_winget = out_dir / "winget"
    out_homebrew = out_dir / "homebrew"
    out_winget.mkdir(parents=True, exist_ok=True)
    out_homebrew.mkdir(parents=True, exist_ok=True)
    for name, content in winget_files.items():
        path = out_winget / name
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(path)
    cask_out = out_homebrew / (cask_path.name if cask_path is not None else HOMEBREW_CASK.name)
    cask_out.write_text(cask_text, encoding="utf-8", newline="\n")
    written.append(cask_out)
    return written


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # console Windows có thể không phải UTF-8
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="in version=, tag=, prerelease= ứng với __version__")
    p_check = sub.add_parser("check-tag", help="dừng nếu tag không khớp __version__")
    p_check.add_argument("tag")
    p_notes = sub.add_parser("notes", help="ghi nội dung Release từ CHANGELOG")
    p_notes.add_argument("tag")
    p_notes.add_argument("--out", type=Path, required=True)
    p_notes.add_argument("--allow-missing", action="store_true", help="chỉ cho chạy khô")
    p_notes.add_argument("--signed", action="store_true", help="ghi chú bản phát hành đã ký mã số")
    p_android_notes = sub.add_parser("android-notes", help="ghi nội dung Release Android từ CHANGELOG")
    p_android_notes.add_argument("tag")
    p_android_notes.add_argument("--out", type=Path, required=True)
    p_android_notes.add_argument("--allow-missing", action="store_true", help="chỉ cho chạy khô")
    p_fetch = sub.add_parser("fetch-sources", help="tải sdist của thư viện LGPL và kiểm hash")
    p_fetch.add_argument("--out", type=Path, required=True)
    p_manifests = sub.add_parser("update-manifests", help="tạo manifest Winget và Homebrew từ SHA256SUMS.txt")
    p_manifests.add_argument("tag")
    p_manifests.add_argument("--checksums", type=Path, required=True)
    p_manifests.add_argument("--out", type=Path, required=True)
    p_manifests.add_argument("--date", default=None, help="ngày phát hành YYYY-MM-DD (mặc định UTC hôm nay)")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "android-notes":
            notes = android_release_notes(args.tag, allow_missing=args.allow_missing)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(notes, encoding="utf-8")
            print(f"{args.out}: {len(notes)} ký tự")
            return 0
        version = app_version()
        if args.cmd == "info":
            print(f"version={version}")
            print(f"tag={tag_for_version(version)}")
            print(f"prerelease={'true' if is_prerelease(version) else 'false'}")
        elif args.cmd == "check-tag":
            check_tag(args.tag, version)
            print(f"tag {args.tag} khớp __version__ {version}")
        elif args.cmd == "notes":
            check_tag(args.tag, version)
            notes = release_notes(
                args.tag,
                version,
                allow_missing=args.allow_missing,
                signed=True if args.signed else None,
            )
            args.out.write_text(notes, encoding="utf-8")
            print(f"{args.out}: {len(notes)} ký tự")
        elif args.cmd == "fetch-sources":
            fetch_sources(args.out)
        elif args.cmd == "update-manifests":
            written = update_manifests(
                args.tag,
                version,
                args.checksums,
                args.out,
                release_date=args.date,
            )
            for path in written:
                print(path)
    except (ReleaseError, third_party.LicenseAuditError, OSError) as exc:
        print(f"lỗi: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
