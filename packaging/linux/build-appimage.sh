#!/usr/bin/env bash
# Script đóng gói ZCL Teleport dạng AppImage trên Linux.
# Yêu cầu: Python 3.12+, pip, virtualenv, và appimagetool.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${REPO_DIR}/build/appimage"
APP_DIR="${BUILD_DIR}/AppDir"

echo "[*] Gốc dự án: ${REPO_DIR}"
echo "[*] Thư mục dựng: ${BUILD_DIR}"

rm -rf "${BUILD_DIR}"
mkdir -p "${APP_DIR}/usr/bin"
mkdir -p "${APP_DIR}/usr/lib"
mkdir -p "${APP_DIR}/usr/share/applications"
mkdir -p "${APP_DIR}/usr/share/icons/hicolor/scalable/apps"
mkdir -p "${APP_DIR}/usr/share/metainfo"

# 1. Cài đặt và build PyInstaller bản onedir nếu chưa có
echo "[*] Đang chuẩn bị bản chạy từ PyInstaller..."
cd "${REPO_DIR}"
APP_VERSION="$(python -c 'import teleport; print(teleport.__version__)')"
echo "[*] Phiên bản: ${APP_VERSION}"
if [ "${SKIP_PIP_INSTALL:-0}" != "1" ]; then
    python -m pip install -e ".[gui]" -c packaging/pyinstaller/constraints.txt
fi

# Tạo bản build tạm thời vào AppDir/usr/lib/teleport
# Tách thư viện LGPL (zeroconf, PySide6, shiboken6) thành file .py/.so riêng ngoài PYZ
# và loại bỏ các module Qt không sử dụng.
pyinstaller --noconfirm --clean \
    --name "teleport-gui" \
    --onedir \
    --collect-data "teleport" \
    --collect-submodules "zeroconf" \
    --collect-data "zeroconf" \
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
    --distpath "${APP_DIR}/usr/lib" \
    --workpath "${BUILD_DIR}/pyi-work" \
    packaging/pyinstaller/launcher_gui.py

# Sinh THIRD-PARTY-NOTICES.txt và SOURCE.txt bắt buộc cho tuân thủ GPLv3/LGPL/MIT/OFL
python - "${APP_DIR}/usr/lib/teleport-gui" "${REPO_DIR}" "${APP_VERSION}" <<'PYEOF'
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
    f"ZCL Teleport {app_version} — Thông báo giấy phép bên thứ ba (Linux AppImage)\n",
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

# Liên kết file chạy vào usr/bin
ln -sf "../lib/teleport-gui/teleport-gui" "${APP_DIR}/usr/bin/teleport-gui"

# 2. Chép tài nguyên XDG và tệp giấy phép
echo "[*] Đang chép tệp desktop, metainfo, biểu tượng và giấy phép..."
cp "${SCRIPT_DIR}/io.github.nhacongdong.teleport.desktop" "${APP_DIR}/usr/share/applications/"
cp "${SCRIPT_DIR}/io.github.nhacongdong.teleport.metainfo.xml" "${APP_DIR}/usr/share/metainfo/"
cp "${SCRIPT_DIR}/io.github.nhacongdong.teleport.desktop" "${APP_DIR}/"
mkdir -p "${APP_DIR}/usr/share/teleport/shell"
cp "${SCRIPT_DIR}/zcl-teleport-dolphin.desktop" "${APP_DIR}/usr/share/teleport/shell/"
cp "${SCRIPT_DIR}/zcl-teleport-nautilus.py" "${APP_DIR}/usr/share/teleport/shell/"
cp "${SCRIPT_DIR}/zcl-teleport-nautilus-script.sh" "${APP_DIR}/usr/share/teleport/shell/"
chmod +x "${APP_DIR}/usr/share/teleport/shell/zcl-teleport-nautilus-script.sh"
cp "${REPO_DIR}/LICENSE" "${APP_DIR}/"
cp "${APP_DIR}/usr/lib/teleport-gui/THIRD-PARTY-NOTICES.txt" "${APP_DIR}/"
cp "${APP_DIR}/usr/lib/teleport-gui/SOURCE.txt" "${APP_DIR}/"
test -f "${APP_DIR}/THIRD-PARTY-NOTICES.txt"
test -f "${APP_DIR}/SOURCE.txt"

# Tạo icon SVG từ logo (trùng App ID để dùng chung chuẩn XDG/AppStream/Flatpak)
python -c '
from teleport.ui import logo
with open("'${APP_DIR}'/usr/share/icons/hicolor/scalable/apps/io.github.nhacongdong.teleport.svg", "wb") as f:
    f.write(logo.SVG)
'
cp "${APP_DIR}/usr/share/icons/hicolor/scalable/apps/io.github.nhacongdong.teleport.svg" "${APP_DIR}/io.github.nhacongdong.teleport.svg"

# 3. Tạo AppRun
cat << 'EOF' > "${APP_DIR}/AppRun"
#!/bin/sh
HERE="$(dirname "$(readlink -f "${0}")")"
export PATH="${HERE}/usr/bin:${PATH}"
export LD_LIBRARY_PATH="${HERE}/usr/lib:${HERE}/usr/lib/teleport-gui/_internal:${LD_LIBRARY_PATH}"
export XDG_DATA_DIRS="${HERE}/usr/share:${XDG_DATA_DIRS}"
exec "${HERE}/usr/bin/teleport-gui" "$@"
EOF
chmod +x "${APP_DIR}/AppRun"

# 4. Tải appimagetool phiên bản cố định kèm xác minh SHA-256 bắt buộc và đóng gói
APPIMAGETOOL_VERSION="${APPIMAGETOOL_VERSION:-1.9.1}"
APPIMAGETOOL_SHA256="${APPIMAGETOOL_SHA256:-ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0}"
APPIMAGETOOL="${APPIMAGETOOL:-${BUILD_DIR}/appimagetool-${APPIMAGETOOL_VERSION}}"
if [ ! -f "${APPIMAGETOOL}" ]; then
    echo "[*] Đang tải appimagetool ${APPIMAGETOOL_VERSION}..."
    mkdir -p "$(dirname "${APPIMAGETOOL}")"
    curl -fsSL -o "${APPIMAGETOOL}" \
        "https://github.com/AppImage/appimagetool/releases/download/${APPIMAGETOOL_VERSION}/appimagetool-x86_64.AppImage"
fi
echo "${APPIMAGETOOL_SHA256}  ${APPIMAGETOOL}" | sha256sum -c -
chmod +x "${APPIMAGETOOL}"

OUTPUT_NAME="${REPO_DIR}/dist/Teleport-${APP_VERSION}-x86_64.AppImage"
mkdir -p "${REPO_DIR}/dist"

echo "[*] Đang đóng gói ${OUTPUT_NAME}..."
export APPIMAGE_EXTRACT_AND_RUN=1
ARCH=x86_64 "${APPIMAGETOOL}" "${APP_DIR}" "${OUTPUT_NAME}"
cp "${OUTPUT_NAME}" "${REPO_DIR}/dist/Teleport-x86_64.AppImage"

echo "[+] Hoàn tất! File AppImage đã được tạo tại: ${OUTPUT_NAME}"
