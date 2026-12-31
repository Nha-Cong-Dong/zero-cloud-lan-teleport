"""Unit test cho đường hầm ADB qua cáp USB (`net/usb_adb.py`)."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from teleport.net.usb_adb import (
    AdbTunnelError,
    AdbTunnelManager,
    parse_adb_devices_output,
    validate_adb_serial,
)


def test_parse_adb_devices_filters_ready_devices_only() -> None:
    sample = """
* daemon not running; starting now at tcp:5037
* daemon started successfully
List of devices attached
R58M12345AB\tdevice
emulator-5554\tdevice
BADSERIAL1\tunauthorized
OFFLINE99\toffline
--injected-flag\tdevice
"""
    assert parse_adb_devices_output(sample) == ["R58M12345AB", "emulator-5554"]


def test_validate_adb_serial_rejects_injection() -> None:
    assert validate_adb_serial("R58M12345AB") == "R58M12345AB"
    assert validate_adb_serial("192.168.1.5:5555") == "192.168.1.5:5555"
    for bad in ("", "-s", "--help", "abc; rm -rf /", "abc def"):
        with pytest.raises(AdbTunnelError):
            validate_adb_serial(bad)


async def test_adb_tunnel_manager_lifecycle() -> None:
    calls: list[list[str]] = []

    async def fake_runner(args: Sequence[str], _timeout: float) -> tuple[int, str, str]:
        calls.append(list(args))
        if args[1] == "devices":
            return 0, "List of devices attached\nPIXEL9PRO\tdevice\n", ""
        if "forward" in args and "--remove" not in args:
            return 0, "51234\n", ""
        if "--remove" in args:
            return 0, "", ""
        return 1, "", "unknown"

    mgr = AdbTunnelManager(adb_path="adb", runner=fake_runner)
    assert mgr.available is True
    assert await mgr.list_devices() == ["PIXEL9PRO"]

    tunnel = await mgr.ensure_forward("PIXEL9PRO", remote_port=47474)
    assert tunnel.local_host == "127.0.0.1"
    assert tunnel.local_port == 51234
    assert tunnel.remote_port == 47474

    # Gọi lại trả đúng tunnel cũ, không chạy thêm subprocess
    same = await mgr.ensure_forward("PIXEL9PRO", remote_port=47474)
    assert same == tunnel
    assert len(calls) == 2

    await mgr.close_all()
    assert mgr.active_tunnels == {}
    assert calls[-1] == ["adb", "-s", "PIXEL9PRO", "forward", "--remove", "tcp:51234"]


async def test_adb_tunnel_manager_unavailable_raises() -> None:
    mgr = AdbTunnelManager(adb_path="")
    assert mgr.available is False
    with pytest.raises(AdbTunnelError):
        await mgr.list_devices()
