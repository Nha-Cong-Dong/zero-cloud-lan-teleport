"""Các lệnh xem danh tính, quét thiết bị và hủy ghép đôi (`identity`, `list`, `unpair`)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import unicodedata
from pathlib import Path
from typing import TextIO

from teleport.app.devices import AmbiguousDevice, DeviceNotFound, DeviceView
from teleport.app.node import (
    SCAN_TIMEOUT,
    ConfigDirError,
    DiscoveryUnavailable,
    MdnsOptions,
    scan_devices,
    unpair_offline,
)
from teleport.app.settings import Settings
from teleport.cli.messages import (
    _NODE_LOCKED_HINT,
    _config,
    _config_dir_error,
    _error_text,
    _name_label,
    _os_label,
    _Output,
    _paired_label,
    _trusted_lookup_error,
    _utc_now,
    _view_dict,
)
from teleport.cli.runtime import _handle_ctrl_break
from teleport.lock import NodeLockedError
from teleport.net.connection import DEFAULT_PORT
from teleport.paths import config_dir
from teleport.trust.identity import IdentityError, format_fingerprint, load_or_create_identity
from teleport.trust.store import TrustStoreError


def cmd_identity(args: argparse.Namespace) -> int:
    directory = args.config_dir or config_dir()
    try:
        identity = load_or_create_identity(directory)
    except OSError as e:  # ví dụ đường dẫn là một file
        _config_dir_error(_Output(sys.stdout, sys.stderr, False), directory, e)
        return 1
    port = Settings.load(directory).port or DEFAULT_PORT
    print(f"Mã thiết bị:   {identity.device_id}")
    print(f"Pin ngắn:      {identity.short_fingerprint}")
    print(f"Fingerprint:   {format_fingerprint(identity.fingerprint)}")
    print(f"Cổng:          {port}")
    print(f"Thư mục:       {directory}")
    return 0


async def run_list(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """`teleport list`: duyệt mDNS vài giây rồi in các thiết bị; không giữ `node.lock`, không quảng bá.

    Nếu có tiến trình daemon đang chạy nền, lấy danh sách tức thời qua IPC mà không cần chờ quét.
    """
    import teleport.cli as _cli

    output = _Output(out, err, bool(getattr(args, "json", False)))
    directory = _config(args)

    # Thử lấy danh sách tức thời qua IPC daemon nếu đang có tiến trình chạy nền
    ipc_client = await _cli.try_connect_ipc(directory)
    if ipc_client is not None:
        try:
            res = await ipc_client.list_devices()
            devices = [
                DeviceView(
                    device_id=d["device_id"],
                    name=d["name"],
                    os=d.get("os"),
                    paired=d.get("paired", False),
                    online=d.get("online", False),
                    connected=False,
                    addresses=tuple(d.get("addresses", ())),
                    port=d.get("port"),
                )
                for d in res.get("devices", [])
            ]
            self_info = res.get("self", {})
            self_id = self_info.get("device_id", "")
            self_name = self_info.get("name", "")
            self_port = self_info.get("port", 0)

            _render_list_output(output, out, self_id, self_name, self_port, devices)
            return 0
        finally:
            await ipc_client.close()

    interfaces = getattr(args, "mdns_interface", None)
    mdns = MdnsOptions(advertise=False, interfaces=tuple(interfaces)) if interfaces else None
    timeout = getattr(args, "timeout", None) or SCAN_TIMEOUT
    try:
        result = await scan_devices(directory, timeout=timeout, mdns=mdns)
    except IdentityError as e:
        output.error("identity_error", str(e))
        return 1
    except TrustStoreError as e:
        output.error("trust_store_error", str(e))
        return 1
    except ConfigDirError as e:
        _config_dir_error(output, e.path, e.error)
        return 1
    except DiscoveryUnavailable as e:
        cause = e.__cause__ if e.__cause__ is not None else e
        output.error("discovery_error", f"Không bật được khám phá mDNS ({_error_text(cause)}).")
        return 1

    _render_list_output(output, out, result.device_id, result.name, result.port, list(result.devices))
    return 0


def _render_list_output(
    output: _Output,
    out: TextIO,
    self_id: str,
    self_name: str,
    self_port: int,
    devices: list[DeviceView],
) -> None:
    if output.json:
        obj = {
            "time": _utc_now(),
            "self": {"device_id": self_id, "name": self_name, "port": self_port},
            "devices": [_view_dict(v) for v in devices],
        }
        print(json.dumps(obj, ensure_ascii=False), file=out, flush=True)
        return

    online = [v for v in devices if v.online]
    offline_paired = [v for v in devices if v.paired and not v.online]
    text = [f"Máy này: {_name_label(self_name)} ({self_id[:8]}), cổng {self_port}"]
    if online:
        text.append("Thiết bị trong mạng:")
        for v in online:
            where = ", ".join(f"[{ip}]:{v.port}" if ":" in ip else f"{ip}:{v.port}" for ip in v.addresses)
            text.append(
                f"  {_name_label(v.name)}  {v.device_id[:8]}  {_os_label(v.os)}  {_paired_label(v)}  {where}"
            )
    else:
        text.append(_NO_DEVICES)
    if offline_paired:
        text.append("Thiết bị đã ghép đôi nhưng không thấy trong mạng:")
        text.extend(f"  {_name_label(v.name)}  {v.device_id[:8]}" for v in offline_paired)
    # Gợi ý cài lại (mvp F3): máy chưa ghép đôi trùng tên với một máy đã ghép đôi đang offline.
    offline_names = {_fold(v.name) for v in offline_paired}
    hinted: set[str] = set()
    for v in online:
        key = _fold(v.name)
        if not v.paired and key in offline_names and key not in hinted:
            hinted.add(key)
            text.append(
                f"Có một {_name_label(v.name)} mới chưa ghép đôi. "
                "Nếu máy đó vừa cài lại Teleport, hãy ghép đôi lại."
            )
    output.text(*text)


_NO_DEVICES = (
    "Chưa thấy thiết bị nào. Hãy mở Teleport trên máy kia và kiểm tra hai máy dùng chung một mạng Wi-Fi."
)


def _fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


async def _list_main(args: argparse.Namespace) -> int:
    restore = _handle_ctrl_break(asyncio.get_running_loop(), asyncio.current_task())
    try:
        return await run_list(args, sys.stdout, sys.stderr)
    finally:
        restore()


def cmd_list(args: argparse.Namespace) -> int:
    with asyncio.Runner() as runner:
        try:
            return runner.run(_list_main(args))
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
    output = _Output(sys.stdout, sys.stderr, args.json)
    output.text("Đã hủy.")
    output.event("error", error="cancelled", message="Đã hủy.")
    return 1


async def _try_unpair_ipc(directory: Path, query: str) -> dict[str, object] | None:
    import teleport.cli as _cli

    ipc_client = await _cli.try_connect_ipc(directory)
    if ipc_client is None:
        return None
    try:
        return await ipc_client.unpair(query)
    finally:
        await ipc_client.close()


def cmd_unpair(args: argparse.Namespace) -> int:
    output = _Output(sys.stdout, sys.stderr, args.json)
    query = args.device
    directory = _config(args)

    ipc_resp: dict[str, object] | None = None
    try:
        with asyncio.Runner() as runner:
            ipc_resp = runner.run(_try_unpair_ipc(directory, query))
    except Exception:
        ipc_resp = None

    if ipc_resp is not None:
        if ipc_resp.get("status") == "ok":
            dev_id = str(ipc_resp.get("device_id", ""))
            dev_name = str(ipc_resp.get("name", ""))
            if output.json:
                obj = {"time": _utc_now(), "removed": True, "device_id": dev_id, "name": dev_name}
                print(json.dumps(obj, ensure_ascii=False), flush=True)
            else:
                print(f"Đã hủy ghép đôi với {_name_label(dev_name)} ({dev_id[:8]}).", flush=True)
            return 0
        err_code = str(ipc_resp.get("error", "unpair_failed"))
        if err_code == "device_not_found":
            raw_known = ipc_resp.get("known")
            known_views = [
                DeviceView(
                    device_id=str(item.get("device_id", "")),
                    name=str(item.get("name", "")),
                    os=None,
                    paired=True,
                    online=False,
                    connected=False,
                    addresses=(),
                    port=None,
                )
                for item in (raw_known if isinstance(raw_known, list) else [])
                if isinstance(item, dict)
            ]
            _trusted_lookup_error(output, query, DeviceNotFound(query, known_views))
            return 1
        if err_code == "ambiguous_device":
            raw_cands = ipc_resp.get("candidates")
            cand_views = [
                DeviceView(
                    device_id=str(item.get("device_id", "")),
                    name=str(item.get("name", "")),
                    os=None,
                    paired=True,
                    online=False,
                    connected=False,
                    addresses=(),
                    port=None,
                )
                for item in (raw_cands if isinstance(raw_cands, list) else [])
                if isinstance(item, dict)
            ]
            _trusted_lookup_error(output, query, AmbiguousDevice(query, cand_views))
            return 1
        output.error(err_code, str(ipc_resp.get("detail") or "Không thể hủy ghép đôi qua tiến trình nền."))
        return 1

    try:
        device = unpair_offline(directory, query)
    except OSError as e:
        _config_dir_error(output, directory, e)
        return 1
    except NodeLockedError:
        output.error("node_locked", "Teleport đang chạy với thư mục cấu hình này.", extra=[_NODE_LOCKED_HINT])
        return 1
    except TrustStoreError as e:
        output.error("trust_store_error", str(e))
        return 1
    except (DeviceNotFound, AmbiguousDevice) as e:
        _trusted_lookup_error(output, query, e)
        return 1
    if output.json:
        obj = {"time": _utc_now(), "removed": True, "device_id": device.device_id, "name": device.name}
        print(json.dumps(obj, ensure_ascii=False), flush=True)
    else:
        print(f"Đã hủy ghép đôi với {_name_label(device.name)} ({device.device_id[:8]}).", flush=True)
    return 0
