"""Thao tác ngoại tuyến không giữ `Node` chạy (`find_trusted`, `unpair_offline`, `scan_devices`)."""

from __future__ import annotations

import datetime
import errno
import logging
import math
import os
from collections.abc import Sequence
from pathlib import Path

from teleport import paths
from teleport.app import tombstones
from teleport.app.devices import DeviceNotFound, DeviceRegistry, resolve_trusted
from teleport.app.node_types import (
    _TRANSFER_QUERY_RE,
    SCAN_TIMEOUT,
    AmbiguousTransfer,
    ConfigDirError,
    DiscoveryUnavailable,
    MdnsOptions,
    PendingTransfer,
    ScanResult,
    TransferNotFound,
    _ignore,
    default_device_name,
)
from teleport.app.settings import Settings
from teleport.app.storage import ReceiveDir, TempKind
from teleport.core.resume_state import TombstoneRecord
from teleport.lock import NodeLock
from teleport.trust.identity import CERT_FILE, KEY_FILE, load_or_create_identity
from teleport.trust.store import TrustedDevice, TrustStore

log = logging.getLogger("teleport.app.node")


def find_trusted(config_dir: Path, query: str) -> TrustedDevice:
    """Tìm đúng một thiết bị tin cậy theo tên hoặc tiền tố mã (`resolve_trusted`), chỉ đọc `trusted.json`.

    Không lấy `node.lock`, không tạo file hay thư mục nào. Thư mục cấu hình chưa có →
    DeviceNotFound (`known` rỗng); có mà không phải thư mục → ConfigDirError (kiểm trước khi
    đọc, để mọi hệ điều hành cùng kết quả). Lỗi khác bay ra nguyên trạng: TrustStoreError,
    DeviceNotFound (`known`: mọi thiết bị tin cậy), AmbiguousDevice.
    """
    config_dir = Path(config_dir)
    try:
        if not config_dir.exists():
            raise DeviceNotFound(query, ())
        if not config_dir.is_dir():
            code = errno.ENOTDIR
            raise ConfigDirError(config_dir, NotADirectoryError(code, os.strerror(code), str(config_dir)))
    except OSError as e:
        raise ConfigDirError(config_dir, e) from e
    store = TrustStore.load(config_dir)
    return resolve_trusted(query, store.devices())


def _mentions_device(settings: Settings, device_id: str) -> bool:
    """`settings` có gì của `device_id` phải bỏ khi hủy ghép đôi."""
    return (
        device_id in settings.devices
        or settings.last_conversation == device_id
        or settings.floating_bubble_device == device_id
        or any(w.device_id == device_id for w in settings.watch_portals)
        or any(s.peer_device_id == device_id for s in settings.sync_pairs)
    )


def unpair_offline(config_dir: Path, query: str, *, lock_timeout: float | None = None) -> TrustedDevice:
    """Hủy ghép đôi khi không có node nào chạy: giữ `node.lock`, xóa khỏi `trusted.json`.

    `query` là tên hoặc tiền tố mã thiết bị (`resolve_trusted`). Thư mục cấu hình chưa
    có → DeviceNotFound ngay, không tạo gì. Lỗi bay ra nguyên trạng: NodeLockedError
    (đang có node chạy), TrustStoreError, DeviceNotFound, AmbiguousDevice, OSError
    (không tạo/khóa được, ví dụ đường dẫn là một file). Xóa xong, vẫn giữ khóa, bỏ mục cài
    đặt theo thiết bị của máy đó và `last_conversation` nếu là máy đó trong `settings.json` (chỉ
    ghi khi có một trong hai); không ghi được thì chỉ WARNING (chúng không có hiệu lực vì máy
    không còn tin cậy, và bị bỏ ở lần ghi sau).
    """
    import teleport.app.node as _node

    config_dir = Path(config_dir)
    if not config_dir.exists():
        raise DeviceNotFound(query, ())
    lock = NodeLock(config_dir)
    lock.acquire(timeout=_node.LOCK_TIMEOUT if lock_timeout is None else lock_timeout)
    try:
        store = TrustStore.load(config_dir)
        device = resolve_trusted(query, store.devices())
        removed = store.remove(device.device_id)
        settings = Settings.load(config_dir)
        if _mentions_device(settings, removed.device_id):
            ids = [d.device_id for d in store.devices()]
            try:
                settings.with_device(removed.device_id, None).pruned(ids).save(config_dir)
            except (OSError, ValueError, TypeError, RecursionError) as e:
                log.warning("không xóa được cài đặt theo thiết bị trong settings.json (%s)", type(e).__name__)
        return removed
    finally:
        lock.release()


def _normalize_transfer_query(query: str) -> str:
    if not isinstance(query, str):
        raise ValueError("mã lượt phải là chuỗi")
    normalized = query.strip().lower()
    if not _TRANSFER_QUERY_RE.fullmatch(normalized):
        raise ValueError("mã lượt phải gồm ít nhất 4 ký tự hex (0-9, a-f)")
    return normalized


def _resolve_offline_receive_dir(settings: Settings, receive_dir: Path | None) -> Path:
    if receive_dir is not None:
        return Path(receive_dir)
    if settings.receive_dir is not None:
        return Path(settings.receive_dir)
    return paths.default_receive_dir()


def _scan_pending_in_dir(
    rd: ReceiveDir, own_device_id: str, trusted_devices: Sequence[TrustedDevice]
) -> list[PendingTransfer]:
    trusted_by_id = {d.device_id: d for d in trusted_devices}
    scans = rd.scan_temps(own_device_id, trusted_by_id.keys())
    items: list[PendingTransfer] = []
    for scan in scans:
        if scan.kind is not TempKind.RUNNING or scan.record is None:
            continue
        record = scan.record
        files = record.offer.files
        files_total = len(files)
        files_done = record.verified
        bytes_done = sum(f.size for f in files[:files_done])
        total_bytes = sum(f.size for f in files)
        trusted = trusted_by_id.get(record.sender)
        device_name = trusted.name if trusted is not None else record.sender[:8]
        items.append(
            PendingTransfer(
                transfer_id=scan.transfer_id,
                device_id=record.sender,
                device_name=device_name,
                files_total=files_total,
                files_done=files_done,
                bytes_done=bytes_done,
                total_bytes=total_bytes,
                last_activity=scan.last_activity,
            )
        )
    return items


def _check_existing_config_dir(config_dir: Path) -> bool:
    """Trả False nếu `config_dir` chưa tồn tại; ném `ConfigDirError` nếu tồn tại mà không phải thư mục."""
    try:
        if not config_dir.exists():
            return False
        if not config_dir.is_dir():
            code = errno.ENOTDIR
            raise ConfigDirError(config_dir, NotADirectoryError(code, os.strerror(code), str(config_dir)))
    except OSError as e:
        raise ConfigDirError(config_dir, e) from e
    return True


def list_pending_offline(config_dir: Path, *, receive_dir: Path | None = None) -> list[PendingTransfer]:
    """Liệt kê các lượt nhận dở trên đĩa khi không có node nào đang chạy.

    Kiểm tra `config_dir` trước khi lấy `node.lock`; không tạo danh tính mới nếu chưa có.
    """
    import teleport.app.node as _node

    config_dir = Path(config_dir)
    if not _check_existing_config_dir(config_dir):
        return []
    lock = NodeLock(config_dir)
    lock.acquire(timeout=_node.LOCK_TIMEOUT)
    try:
        cert_path = config_dir / CERT_FILE
        key_path = config_dir / KEY_FILE
        if not (cert_path.is_file() and key_path.is_file()):
            return []
        identity = load_or_create_identity(config_dir)
        store = TrustStore.load(config_dir)
        settings = Settings.load(config_dir)
        target_dir = _resolve_offline_receive_dir(settings, receive_dir)
        if not (target_dir.is_dir() and (target_dir / ".teleport").is_dir()):
            return []
        rd = ReceiveDir.open(target_dir)
        try:
            return _scan_pending_in_dir(rd, identity.device_id, store.devices())
        finally:
            rd.close()
    finally:
        lock.release()


def cancel_pending_offline(
    config_dir: Path,
    query: str | None = None,
    *,
    cancel_all: bool = False,
    receive_dir: Path | None = None,
) -> list[PendingTransfer]:
    """Hủy một hoặc toàn bộ lượt nhận dở trên đĩa khi không có node nào đang chạy.

    Xóa thư mục tạm của từng lượt khớp và luôn ghi bia mộ `reason="user", unsent=True`
    vào `tombstones.json` để lần kết nối sau báo hủy cho máy gửi.
    """
    import teleport.app.node as _node

    if cancel_all and query is not None:
        raise ValueError("không truyền đồng thời query và cancel_all=True")
    normalized_query: str | None = None
    if not cancel_all:
        if query is None:
            raise ValueError("cần truyền mã lượt hoặc cancel_all=True")
        normalized_query = _normalize_transfer_query(query)

    config_dir = Path(config_dir)
    if not _check_existing_config_dir(config_dir):
        if cancel_all:
            return []
        assert query is not None
        raise TransferNotFound(query)

    lock = NodeLock(config_dir)
    lock.acquire(timeout=_node.LOCK_TIMEOUT)
    try:
        cert_path = config_dir / CERT_FILE
        key_path = config_dir / KEY_FILE
        if not (cert_path.is_file() and key_path.is_file()):
            if cancel_all:
                return []
            assert query is not None
            raise TransferNotFound(query)
        identity = load_or_create_identity(config_dir)
        store = TrustStore.load(config_dir)
        settings = Settings.load(config_dir)
        target_dir = _resolve_offline_receive_dir(settings, receive_dir)
        if not (target_dir.is_dir() and (target_dir / ".teleport").is_dir()):
            if cancel_all:
                return []
            assert query is not None
            raise TransferNotFound(query)

        rd = ReceiveDir.open(target_dir)
        try:
            pending = _scan_pending_in_dir(rd, identity.device_id, store.devices())
            if cancel_all:
                targets = pending
                if not targets:
                    return []
            else:
                assert normalized_query is not None and query is not None
                matches = [p for p in pending if p.transfer_id.lower().startswith(normalized_query)]
                if not matches:
                    raise TransferNotFound(query)
                if len(matches) > 1:
                    raise AmbiguousTransfer(query, [m.transfer_id for m in matches])
                targets = matches

            for item in targets:
                rd.discard_temp(item.transfer_id, own_device_id=identity.device_id)
        finally:
            rd.close()

        records = tombstones.load(config_dir)
        now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
        cancelled_keys = {(item.device_id, "receive", item.transfer_id) for item in targets}
        kept = [r for r in records if (r.device_id, r.direction, r.transfer_id) not in cancelled_keys]
        for item in targets:
            kept.append(
                TombstoneRecord(
                    device_id=item.device_id,
                    direction="receive",
                    transfer_id=item.transfer_id,
                    reason="user",
                    unsent=True,
                    at=now,
                )
            )
        tombstones.save(config_dir, kept)
        return targets
    finally:
        lock.release()


async def scan_devices(
    config_dir: Path, *, timeout: float = SCAN_TIMEOUT, mdns: MdnsOptions | None = None
) -> ScanResult:
    """Duyệt mDNS trong `timeout` giây rồi trả các thiết bị thấy được (`teleport list`).

    Không giữ `node.lock`, không quảng bá máy này (bỏ qua `mdns.advertise`). Tạo danh
    tính nếu chưa có (cần `device_id` để bỏ qua chính máy này). `timeout` không phải số
    hữu hạn trong (0, MAX_SCAN_TIMEOUT] → ValueError. Lỗi: ConfigDirError (OSError của
    thư mục cấu hình), IdentityError, TrustStoreError, DiscoveryUnavailable (không bật
    được mDNS).
    """
    import teleport.app.node as _node

    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int | float)
        or not math.isfinite(timeout)
        or not 0 < timeout <= _node.MAX_SCAN_TIMEOUT
    ):
        raise ValueError(f"timeout phải là số giây trong (0, {_node.MAX_SCAN_TIMEOUT:g}]")
    if mdns is not None and not isinstance(mdns, MdnsOptions):
        raise TypeError("mdns phải là None hoặc MdnsOptions")
    config_dir = Path(config_dir)
    try:
        identity = load_or_create_identity(config_dir)
        store = TrustStore.load(config_dir)
        settings = Settings.load(config_dir)
    except OSError as e:
        raise ConfigDirError(config_dir, e) from e
    opts = mdns or MdnsOptions(advertise=False)
    trusted = store.devices()
    m: _node.MdnsDiscovery | None = None
    try:
        try:
            m = _node.MdnsDiscovery(
                interfaces=opts.interfaces,
                probe_interval=opts.probe_interval,
                resolve_timeout=opts.resolve_timeout,
                probe_tick=opts.probe_tick,
            )
            await m.start()
            m.set_priority([d.device_id for d in trusted])
            await m.start_browsing(self_device_id=identity.device_id, on_event=_ignore)
        except Exception as e:
            raise DiscoveryUnavailable(f"không bật được khám phá mDNS: {e or type(e).__name__}") from e
        await _node.asyncio.sleep(timeout)
        seen = list(m.devices.values())
    finally:
        if m is not None:
            await m.close()
    registry = DeviceRegistry(identity.device_id)
    registry.set_trusted(trusted)
    for device in seen:
        registry.seen(device)
    return ScanResult(
        device_id=identity.device_id,
        name=settings.name or default_device_name(identity),
        port=settings.port or _node.DEFAULT_PORT,
        devices=registry.views(),
    )
