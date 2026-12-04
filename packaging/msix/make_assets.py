"""Dựng bộ ảnh PNG cho gói MSIX của ZCL Teleport từ hàm vẽ gốc `teleport.ui.tray._draw`.

Tài sản sinh ra nằm trong `packaging/msix/assets/` và dùng trực tiếp logo nội bộ
của dự án (cùng giấy phép GPL-3.0-or-later). Chạy từ gốc repo trong môi trường đã cài
extra `gui`:

    python packaging/msix/make_assets.py           # ghi các file PNG vào packaging/msix/assets/
    python packaging/msix/make_assets.py --check   # chỉ kiểm tra khớp, không ghi
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

SQUARE_ASSETS: tuple[tuple[str, int], ...] = (
    ("StoreLogo.png", 50),
    ("Square44x44Logo.png", 44),
    ("SmallTile.png", 71),
    ("Square150x150Logo.png", 150),
    ("LargeTile.png", 310),
)
WIDE_ASSET_NAME = "Wide310x150Logo.png"
WIDE_SIZE = (310, 150)
WIDE_ICON_SIZE = 110


def _png_assets() -> dict[str, bytes]:
    """Vẽ đủ bộ ảnh PNG chuẩn Microsoft Store bằng Qt offscreen."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter

    from teleport.ui import tray

    def _to_png_bytes(paintable: object, name: str) -> bytes:
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not paintable.save(buffer, "PNG"):  # type: ignore[attr-defined]
            raise RuntimeError(f"không ghi được PNG cho {name}")
        buffer.close()
        return bytes(data.data())

    app = QGuiApplication.instance() or QGuiApplication([sys.argv[0]])
    outputs: dict[str, bytes] = {}
    for filename, size in SQUARE_ASSETS:
        pixmap = tray._draw(size)
        outputs[filename] = _to_png_bytes(pixmap, filename)

    width, height = WIDE_SIZE
    wide_image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    wide_image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(wide_image)
    wide_icon = tray._draw(WIDE_ICON_SIZE)
    painter.drawPixmap((width - WIDE_ICON_SIZE) // 2, (height - WIDE_ICON_SIZE) // 2, wide_icon)
    painter.end()
    outputs[WIDE_ASSET_NAME] = _to_png_bytes(wide_image, WIDE_ASSET_NAME)

    del app
    return outputs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dựng bộ ảnh PNG MSIX cho ZCL Teleport.")
    parser.add_argument("--check", action="store_true", help="chỉ kiểm tra file hiện có, không ghi")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    assets = _png_assets()
    if args.check:
        mismatched = [
            name
            for name, content in assets.items()
            if not (ASSETS_DIR / name).is_file() or (ASSETS_DIR / name).read_bytes() != content
        ]
        if mismatched:
            print(
                f"Các ảnh MSIX chưa có hoặc đã cũ ({', '.join(mismatched)}): chạy lại make_assets.py",
                file=sys.stderr,
            )
            return 1
        print(f"Đủ {len(assets)} ảnh MSIX trong {ASSETS_DIR} và khớp với tray._draw")
        return 0

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for name, content in assets.items():
        (ASSETS_DIR / name).write_bytes(content)
    print(f"Đã ghi {len(assets)} ảnh PNG vào {ASSETS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
