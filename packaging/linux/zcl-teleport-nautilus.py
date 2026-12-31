"""Nautilus (GNOME Files) context menu extension cho ZCL Teleport (tầng 1, GPL-3.0-or-later)."""

from __future__ import annotations

import locale
import os
import subprocess
from urllib.parse import unquote, urlparse

from gi.repository import GObject, Nautilus  # type: ignore[import-not-found]

_EXEC = os.environ.get("ZCL_TELEPORT_BIN", "teleport-gui")


def _label() -> str:
    lang = (locale.getlocale()[0] or os.environ.get("LANG", "")).lower()
    return "Gửi bằng ZCL Teleport" if lang.startswith("vi") else "Send with ZCL Teleport"


def _local_paths(files: list[object]) -> list[str]:
    result: list[str] = []
    for item in files:
        uri = item.get_uri()  # type: ignore[attr-defined]
        parsed = urlparse(uri)
        if parsed.scheme == "file":
            path = unquote(parsed.path)
            if path:
                result.append(path)
    return result


class ZclTeleportMenuProvider(GObject.GObject, Nautilus.MenuProvider):  # type: ignore[misc]
    """Thêm mục 'Gửi bằng ZCL Teleport' vào menu chuột phải tầng 1 của Nautilus."""

    def _activate(self, _menu: object, paths: list[str]) -> None:
        if not paths:
            return
        subprocess.Popen([_EXEC, "--send", *paths], start_new_session=True)

    def get_file_items(self, *args: object) -> list[object]:
        # Nautilus 43+ truyền (files,), bản cũ truyền (window, files)
        files = args[-1] if args else []
        paths = _local_paths(list(files))  # type: ignore[arg-type]
        if not paths:
            return []
        item = Nautilus.MenuItem(
            name="ZclTeleport::SendFiles",
            label=_label(),
            tip="ZCL Teleport",
            icon="teleport",
        )
        item.connect("activate", self._activate, paths)
        return [item]
