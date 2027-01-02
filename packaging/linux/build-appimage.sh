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
mkdir -p "${APP_DIR}/usr/share/licenses/io.github.nhacongdong.teleport"

# 1. Cài đặt và build PyInstaller bản onedir qua teleport-gui.spec
echo "[*] Đang chuẩn bị bản chạy từ PyInstaller (teleport-gui.spec)..."
cd "${REPO_DIR}"
APP_VERSION="$(python -c 'import teleport; print(teleport.__version__)')"
echo "[*] Phiên bản: ${APP_VERSION}"
if [ "${SKIP_PIP_INSTALL:-0}" != "1" ]; then
    python -m pip install -e ".[gui]" -r packaging/pyinstaller/requirements.txt -c packaging/pyinstaller/constraints.txt
fi

# Dùng chung packaging/pyinstaller/teleport-gui.spec để tách file .py của thư viện LGPL
# (zeroconf, PySide6, shiboken6) ra khỏi PYZ và xuất đầy đủ LICENSE, THIRD-PARTY-NOTICES.txt,
# SOURCE.txt cùng thư mục licenses/.
pyinstaller --noconfirm --clean \
    --distpath "${APP_DIR}/usr/lib" \
    --workpath "${BUILD_DIR}/pyi-work" \
    packaging/pyinstaller/teleport-gui.spec

# Xác nhận thư viện LGPL được đóng gói tách khỏi PYZ (tuân thủ LGPL-2.1/LGPL-3.0)
test -f "${APP_DIR}/usr/lib/teleport-gui/teleport-gui"
test -f "${APP_DIR}/usr/lib/teleport-gui/_internal/zeroconf/__init__.py"
test -f "${APP_DIR}/usr/lib/teleport-gui/_internal/PySide6/__init__.py"
test -f "${APP_DIR}/usr/lib/teleport-gui/_internal/shiboken6/__init__.py"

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

for item in LICENSE THIRD-PARTY-NOTICES.txt SOURCE.txt; do
    cp "${APP_DIR}/usr/lib/teleport-gui/${item}" "${APP_DIR}/${item}"
    cp "${APP_DIR}/usr/lib/teleport-gui/${item}" "${APP_DIR}/usr/share/licenses/io.github.nhacongdong.teleport/${item}"
    test -f "${APP_DIR}/${item}"
done
cp -R "${APP_DIR}/usr/lib/teleport-gui/licenses" "${APP_DIR}/licenses"
cp -R "${APP_DIR}/usr/lib/teleport-gui/licenses" "${APP_DIR}/usr/share/licenses/io.github.nhacongdong.teleport/licenses"
test -f "${APP_DIR}/licenses/LGPL-3.0-only.txt"

# Tạo icon SVG từ logo (trùng App ID để dùng chung chuẩn XDG/AppStream/Flatpak)
ICON_PATH="${APP_DIR}/usr/share/icons/hicolor/scalable/apps/io.github.nhacongdong.teleport.svg"
python -c '
import pathlib, sys
from teleport.ui import logo
pathlib.Path(sys.argv[1]).write_bytes(logo.SVG)
' "${ICON_PATH}"
cp "${ICON_PATH}" "${APP_DIR}/io.github.nhacongdong.teleport.svg"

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
