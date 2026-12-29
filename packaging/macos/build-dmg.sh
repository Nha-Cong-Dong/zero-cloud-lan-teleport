#!/usr/bin/env bash
# Script đóng gói ZCL Teleport dạng file .dmg trên macOS.
# Yêu cầu: macOS, Python 3.12+, PySide6, và công cụ hdiutil (có sẵn trên macOS).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${REPO_DIR}/build/macos"
DIST_DIR="${REPO_DIR}/dist"
APP_NAME="Teleport.app"
APP_BUNDLE="${BUILD_DIR}/${APP_NAME}"

echo "[*] Gốc dự án: ${REPO_DIR}"
echo "[*] Thư mục dựng: ${BUILD_DIR}"

rm -rf "${BUILD_DIR}"
mkdir -p "${BUILD_DIR}"
mkdir -p "${DIST_DIR}"

# 1. Lấy phiên bản
cd "${REPO_DIR}"
APP_VERSION="$(python -c 'import teleport; print(teleport.__version__)')"
echo "[*] Phiên bản: ${APP_VERSION}"

# 2. Build bằng PyInstaller
echo "[*] Đang đóng gói ứng dụng với PyInstaller..."
if [ "${SKIP_PIP_INSTALL:-0}" != "1" ]; then
    python -m pip install -e ".[gui]" -c packaging/pyinstaller/constraints.txt
fi
pyinstaller --noconfirm --clean \
    --name "Teleport" \
    --windowed \
    --onedir \
    --collect-data "teleport" \
    --collect-submodules "zeroconf" \
    --module-collection-mode "zeroconf:py" \
    --module-collection-mode "PySide6:py" \
    --module-collection-mode "shiboken6:py" \
    --exclude-module "tkinter" \
    --exclude-module "pytest" \
    --exclude-module "PySide6.QtConcurrent" \
    --exclude-module "PySide6.QtDBus" \
    --exclude-module "PySide6.QtDesigner" \
    --exclude-module "PySide6.QtHelp" \
    --exclude-module "PySide6.QtOpenGL" \
    --exclude-module "PySide6.QtOpenGLWidgets" \
    --exclude-module "PySide6.QtPdf" \
    --exclude-module "PySide6.QtPdfWidgets" \
    --exclude-module "PySide6.QtPrintSupport" \
    --exclude-module "PySide6.QtQml" \
    --exclude-module "PySide6.QtQuick" \
    --exclude-module "PySide6.QtQuickControls2" \
    --exclude-module "PySide6.QtQuickWidgets" \
    --exclude-module "PySide6.QtSql" \
    --exclude-module "PySide6.QtSvgWidgets" \
    --exclude-module "PySide6.QtTest" \
    --exclude-module "PySide6.QtUiTools" \
    --exclude-module "PySide6.QtXml" \
    --distpath "${BUILD_DIR}/pyi-dist" \
    --workpath "${BUILD_DIR}/pyi-work" \
    packaging/pyinstaller/launcher_gui.py

# Sinh THIRD-PARTY-NOTICES.txt và SOURCE.txt bắt buộc cho tuân thủ GPLv3/LGPL/MIT/OFL
python - "${BUILD_DIR}/pyi-dist/Teleport" "${REPO_DIR}" "${APP_VERSION}" <<'PYEOF'
import importlib.metadata as md
import subprocess
import sys
from pathlib import Path

dist_dir = Path(sys.argv[1])
repo_dir = Path(sys.argv[2])
app_version = sys.argv[3]
sha = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True).strip()

pkgs = ["cryptography", "zeroconf", "ifaddr", "PySide6-Essentials", "shiboken6"]
notices = [
    f"ZCL Teleport {app_version} — Thông báo giấy phép bên thứ ba (macOS DMG)\n",
    "Dự án phát hành theo GPL-3.0-or-later (xem tệp LICENSE đi kèm).\n",
    "Các thư viện LGPL (PySide6, shiboken6, zeroconf) được đóng gói ở dạng tệp riêng trong _internal/.\n",
]
for name in pkgs:
    try:
        d = md.distribution(name)
        lic = d.metadata.get("License-Expression") or d.metadata.get("License") or "Xem metadata gói"
        notices.append(f"\n=== {d.metadata['Name']} {d.version} ({lic}) ===\n")
        for f in d.files or ():
            if any(k in f.name.lower() for k in ("license", "copying", "notice")):
                p = Path(d.locate_file(f))
                if p.is_file():
                    notices.append(p.read_text(encoding="utf-8", errors="replace") + "\n")
    except md.PackageNotFoundError:
        pass

for label, rel in (
    ("Fluent UI System Icons (MIT)", "src/teleport/ui/assets/icons/LICENSE"),
    ("Bricolage Grotesque (OFL-1.1)", "src/teleport/ui/assets/fonts/OFL.txt"),
):
    p = repo_dir / rel
    if p.is_file():
        notices.append(f"\n=== {label} ===\n" + p.read_text(encoding="utf-8", errors="replace") + "\n")

(dist_dir / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(notices), encoding="utf-8")
(dist_dir / "SOURCE.txt").write_text(
    f"ZCL Teleport {app_version}\n"
    f"Commit: {sha}\n"
    "Mã nguồn đầy đủ: https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport\n"
    "Giấy phép: GPL-3.0-or-later\n",
    encoding="utf-8",
)
PYEOF

# 3. Tạo cấu trúc .app bundle
echo "[*] Đang tạo cấu trúc ${APP_NAME}..."
mkdir -p "${APP_BUNDLE}/Contents/MacOS"
mkdir -p "${APP_BUNDLE}/Contents/Resources"

# Chép các file thực thi và thư viện
cp -R "${BUILD_DIR}/pyi-dist/Teleport/"* "${APP_BUNDLE}/Contents/MacOS/"

# Sinh file Info.plist
sed "s/@APP_VERSION@/${APP_VERSION}/g" "${SCRIPT_DIR}/Info.plist.in" > "${APP_BUNDLE}/Contents/Info.plist"

# Chép biểu tượng nếu có
if [ -f "${SCRIPT_DIR}/teleport.icns" ]; then
    cp "${SCRIPT_DIR}/teleport.icns" "${APP_BUNDLE}/Contents/Resources/"
fi

# Chép các file giấy phép bắt buộc
cp "${REPO_DIR}/LICENSE" "${APP_BUNDLE}/Contents/Resources/"
cp "${BUILD_DIR}/pyi-dist/Teleport/THIRD-PARTY-NOTICES.txt" "${APP_BUNDLE}/Contents/Resources/"
cp "${BUILD_DIR}/pyi-dist/Teleport/SOURCE.txt" "${APP_BUNDLE}/Contents/Resources/"
test -f "${APP_BUNDLE}/Contents/Resources/THIRD-PARTY-NOTICES.txt"
test -f "${APP_BUNDLE}/Contents/Resources/SOURCE.txt"

# 4. Đóng gói file .dmg bằng hdiutil
DMG_NAME="Teleport-${APP_VERSION}-macOS.dmg"
DMG_PATH="${DIST_DIR}/${DMG_NAME}"
DMG_STAGE="${BUILD_DIR}/dmg_stage"

mkdir -p "${DMG_STAGE}"
cp -R "${APP_BUNDLE}" "${DMG_STAGE}/"
ln -sf /Applications "${DMG_STAGE}/Applications"

echo "[*] Đang nén file DMG bằng hdiutil..."
rm -f "${DMG_PATH}"
hdiutil create -volname "ZCL Teleport" -srcfolder "${DMG_STAGE}" -ov -format UDZO "${DMG_PATH}"

echo "[+] Hoàn tất! File DMG đã được tạo tại: ${DMG_PATH}"
