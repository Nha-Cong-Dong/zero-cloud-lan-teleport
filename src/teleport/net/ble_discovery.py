"""Khám phá và bàn giao tự động qua Bluetooth Low Energy (BLE Central) cho Desktop.

Sử dụng thư viện tùy chọn `bleak` (MIT, khai báo trong extra `[nearby]` của `pyproject.toml`).
Nếu máy không cài `bleak` hoặc không có bộ điều hợp Bluetooth, các hàm trả `BleUnavailableError`
hoặc `is_ble_available() == False` để ứng dụng tiếp tục chạy bình thường qua LAN/QR/USB.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from teleport.core.ble_protocol import (
    BLE_CHAR_HANDOVER_REQ_UUID,
    BLE_CHAR_HANDOVER_RESP_UUID,
    BLE_SERVICE_UUID,
    BleBeacon,
    BleProtocolError,
    decode_beacon,
)

log = logging.getLogger("teleport.net.ble")

DEFAULT_GATT_TIMEOUT = 15.0


class BleUnavailableError(OSError):
    """Máy chưa cài gói `bleak` hoặc không có bộ điều hợp Bluetooth Low Energy sẵn sàng."""


@dataclass(frozen=True, slots=True)
class BleSeenPeer:
    """Thiết bị ở gần phát hiện qua BLE Service Data."""

    ble_address: str
    rssi: int
    beacon: BleBeacon


def _load_bleak() -> Any:
    try:
        return importlib.import_module("bleak")
    except ImportError as exc:
        raise BleUnavailableError(
            "Chưa cài đặt thư viện BLE (`pip install zero-cloud-lan-teleport[nearby]`)"
        ) from exc


def is_ble_available() -> bool:
    """Kiểm tra nhanh xem gói `bleak` có sẵn trong môi trường Python hiện tại không."""
    try:
        _load_bleak()
        return True
    except BleUnavailableError:
        return False


class BleCentralScanner:
    """Bộ quét BLE thụ động tìm beacon 14 byte mang `BLE_SERVICE_UUID` của ZCL Teleport."""

    def __init__(self, on_beacon: Callable[[BleSeenPeer], None]) -> None:
        self._on_beacon = on_beacon
        self._scanner: Any = None
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    async def start(self) -> None:
        if self._running:
            return
        bleak = _load_bleak()

        def _detection_callback(device: Any, adv_data: Any) -> None:
            service_data = getattr(adv_data, "service_data", None) or {}
            payload = service_data.get(BLE_SERVICE_UUID) or service_data.get(BLE_SERVICE_UUID.upper())
            if not payload:
                return
            try:
                beacon = decode_beacon(bytes(payload))
            except BleProtocolError:
                return
            address = str(getattr(device, "address", ""))
            rssi = int(getattr(adv_data, "rssi", -100) or -100)
            if address:
                self._on_beacon(BleSeenPeer(ble_address=address, rssi=rssi, beacon=beacon))

        scanner = bleak.BleakScanner(
            detection_callback=_detection_callback,
            service_uuids=[BLE_SERVICE_UUID],
        )
        try:
            await scanner.start()
        except Exception as exc:
            raise BleUnavailableError(f"Không khởi động được bộ quét BLE: {exc}") from exc
        self._scanner = scanner
        self._running = True

    async def stop(self) -> None:
        self._running = False
        scanner = self._scanner
        self._scanner = None
        if scanner is not None:
            try:
                await scanner.stop()
            except Exception:
                log.debug("lỗi khi dừng BleakScanner", exc_info=True)


async def ble_request_handover(
    ble_address: str,
    request_payload: bytes,
    *,
    timeout: float = DEFAULT_GATT_TIMEOUT,
) -> bytes:
    """Kết nối GATT tới máy Host qua BLE, gửi `BleHandoverRequest` và chờ gói `DirectEndpoint` mã hóa."""
    bleak = _load_bleak()
    loop = asyncio.get_running_loop()
    response_future: asyncio.Future[bytes] = loop.create_future()

    def _on_notify(_sender: Any, data: bytearray) -> None:
        if not response_future.done():
            response_future.set_result(bytes(data))

    try:
        async with bleak.BleakClient(ble_address, timeout=timeout) as client:
            await client.start_notify(BLE_CHAR_HANDOVER_RESP_UUID, _on_notify)
            try:
                await client.write_gatt_char(
                    BLE_CHAR_HANDOVER_REQ_UUID,
                    request_payload,
                    response=True,
                )
                return await asyncio.wait_for(response_future, timeout=timeout)
            finally:
                try:
                    await client.stop_notify(BLE_CHAR_HANDOVER_RESP_UUID)
                except Exception:
                    log.debug("lỗi khi tắt notify BLE handover", exc_info=True)
    except BleUnavailableError:
        raise
    except Exception as exc:
        raise BleUnavailableError(f"GATT handover BLE thất bại tới {ble_address}: {exc}") from exc
