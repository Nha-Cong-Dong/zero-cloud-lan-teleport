"""Kiểm thử hồi quy các lỗi Direct / Sync / Relay / Quick Receive / IPC / IPv6 (đợt kiểm toán v1.18.1)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
from pathlib import Path

import pytest

from teleport.app.direct_mode import DirectModeController
from teleport.app.diskio import DiskExecutor
from teleport.app.ipc import read_ipc_info
from teleport.app.node import Node
from teleport.app.relay import LanRelayBroker, RelayPeerEndpoint
from teleport.app.settings import Settings
from teleport.app.sync_service import FolderSyncService
from teleport.app.transfers import OfferReceived, TransferUpdate
from teleport.core.admission import AdmissionGate, Refusal, Ticket
from teleport.core.direct_link import DirectEndpoint
from teleport.core.links import ConnectResult, LinkTracker
from teleport.core.messages import (
    CAP_QUICK_RECV_V1,
    FileEntry,
    Hello,
    Offer,
    QuickReady,
    SyncFileChunk,
    SyncPullReq,
)
from teleport.core.relay import (
    RelayCryptoError,
    RelayEnvelope,
    RelayError,
    derive_e2e_relay_key_ecdh,
    open_relay_envelope,
)
from teleport.core.stealth_discovery import epoch_for_timestamp
from teleport.core.sync import SyncPairRule, normalize_sync_rel_path
from teleport.net._direct_wifi_linux import LinuxDirectWifiBackend
from teleport.net._direct_wifi_macos import MacOSDirectWifiBackend
from teleport.net._direct_wifi_win import build_wpa2_profile_xml
from teleport.net.connection import ConnectionLostError, open_quick_control
from teleport.net.direct_wifi import DirectWifiError
from teleport.net.usb_adb import AdbTunnelManager
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore

_DEV_A = "a" * 32
_DEV_B = "b" * 32


def test_bug_c06_relay_ecdh_is_blind_to_trusted_bridge(tmp_path: Path) -> None:
    """BUG-C06: Nút trung gian R có đủ cert & fingerprint của A và B vẫn không giải mã được payload."""
    id_a = load_or_create_identity(tmp_path / "a")
    id_b = load_or_create_identity(tmp_path / "b")
    id_r = load_or_create_identity(tmp_path / "r")

    key_ab = derive_e2e_relay_key_ecdh(
        id_a.key_path.read_bytes(), id_b.cert_pem(), id_a.fingerprint, id_b.fingerprint, "route-1"
    )
    key_ba = derive_e2e_relay_key_ecdh(
        id_b.key_path.read_bytes(), id_a.cert_pem(), id_b.fingerprint, id_a.fingerprint, "route-1"
    )
    assert key_ab == key_ba

    # Nút trung gian R thử dẫn xuất bằng khóa riêng của R với A hoặc B -> hoàn toàn sai khóa.
    key_ra = derive_e2e_relay_key_ecdh(
        id_r.key_path.read_bytes(), id_a.cert_pem(), id_a.fingerprint, id_b.fingerprint, "route-1"
    )
    key_rb = derive_e2e_relay_key_ecdh(
        id_r.key_path.read_bytes(), id_b.cert_pem(), id_a.fingerprint, id_b.fingerprint, "route-1"
    )
    assert key_ra != key_ab
    assert key_rb != key_ab

    ep_a = RelayPeerEndpoint(
        device_id=id_a.device_id,
        fingerprint_hex=id_a.fingerprint,
        private_key_pem=id_a.key_path.read_bytes(),
    )
    ep_b = RelayPeerEndpoint(
        device_id=id_b.device_id,
        fingerprint_hex=id_b.fingerprint,
        private_key_pem=id_b.key_path.read_bytes(),
    )
    env = ep_a.pack_chunks(
        route_id="route-1",
        dst_device_id=id_b.device_id,
        dst_fingerprint_hex=id_b.fingerprint,
        dst_cert_pem=id_b.cert_pem(),
        data=b"top-secret-lan-data",
    )[0]
    assert (
        ep_b.unpack_envelope(env, src_fingerprint_hex=id_a.fingerprint, src_cert_pem=id_a.cert_pem())
        == b"top-secret-lan-data"
    )
    with pytest.raises(RelayCryptoError):
        open_relay_envelope(env, e2e_key=key_ra)


@pytest.mark.asyncio
async def test_bug_c07_and_c08_quick_receive_blocks_spoofing_and_post_disable_offers(tmp_path: Path) -> None:
    """BUG-C07 & BUG-C08: chặn giả mạo device_id tin cậy và chặn Offer thứ 2 sau khi tắt Quick Receive."""
    dir_srv = tmp_path / "srv"
    dir_trusted = tmp_path / "trusted"
    recv_dir = tmp_path / "recv"
    recv_dir.mkdir()

    id_trusted = load_or_create_identity(dir_trusted)
    load_or_create_identity(dir_srv)
    TrustStore.load(dir_srv).add(peer_cert_from_pem(id_trusted.cert_pem()), "TrustedLaptop")

    offers: list[OfferReceived] = []

    def on_ev(ev: TransferUpdate) -> None:
        if isinstance(ev, OfferReceived):
            offers.append(ev)

    node = Node(dir_srv, name="Receiver", port=0, mdns=None, receive_dir=recv_dir, on_transfer_event=on_ev)
    async with node:
        assert node.port is not None
        node.quick_receive.enable(ttl=120.0, one_shot=False)

        # 1. Kẻ tấn công ẩn danh giả mạo `device_id` của máy tin cậy -> bị từ chối ngay!
        spoof_hello = Hello(
            protocol=1,
            device_id=id_trusted.device_id,
            name="Evil",
            app_version="1.18.1",
            os="windows",
            capabilities=(CAP_QUICK_RECV_V1,),
        )
        conn_spoof = await open_quick_control(["127.0.0.1"], node.port, spoof_hello)
        try:
            with pytest.raises((ConnectionLostError, EOFError, OSError, TimeoutError)):
                msg = await asyncio.wait_for(conn_spoof.receive(), timeout=2.0)
                if msg is None:
                    raise EOFError("closed")
        finally:
            conn_spoof.abort()
        assert id_trusted.device_id not in node.transfers._controls

        # 2. Máy lạ hợp lệ gửi Offer #1, rồi chủ máy tắt Quick Receive -> Offer #2 phải bị chặn!
        guest_id = "f" * 32
        guest_hello = Hello(
            protocol=1,
            device_id=guest_id,
            name="Guest",
            app_version="1.18.1",
            os="windows",
            capabilities=(CAP_QUICK_RECV_V1,),
        )
        conn_g = await open_quick_control(["127.0.0.1"], node.port, guest_hello)
        try:
            ready = await asyncio.wait_for(conn_g.receive(), timeout=2.0)
            assert isinstance(ready, QuickReady)
            await conn_g.send(Offer("1" * 32, 1048576, (FileEntry("a.txt", 4, 0),)))
            for _ in range(30):
                if len(offers) >= 1:
                    break
                await asyncio.sleep(0.05)
            assert len(offers) == 1
            # `peer_id` nội bộ được cô lập hoàn toàn, khác `guest_id` thô và khác `id_trusted`.
            assert offers[0].key.device_id != id_trusted.device_id

            node.quick_receive.disable(abort_active=False)
            assert node.quick_receive.is_active() is False
            await conn_g.send(Offer("2" * 32, 1048576, (FileEntry("b.txt", 4, 0),)))
            await asyncio.sleep(0.25)
            assert len(offers) == 1  # Offer #2 bị chặn hoàn toàn!
        finally:
            conn_g.abort()


@pytest.mark.asyncio
async def test_bug_c09_c10_h08_direct_host_prefix_and_profile_isolation(tmp_path: Path) -> None:
    """BUG-C09, BUG-C10, BUG-H08: fingerprint 16 hex, tách profile `<name>` khỏi SSID `*`, chặn `-`."""
    xml = build_wpa2_profile_xml("*", "12345678")
    assert "<name>*</name>" in xml  # trong <SSID><name>
    # Thẻ <name> đầu tiên (tên profile cục bộ) KHÔNG phải `*`!
    first_name_start = xml.index("<name>") + len("<name>")
    first_name_end = xml.index("</name>", first_name_start)
    assert xml[first_name_start:first_name_end].startswith("zcl-direct-")

    bad_ep = DirectEndpoint(ssid="-bad-flag", passphrase="password123", ipv4="192.168.49.1", port=47474)
    with pytest.raises(DirectWifiError):
        await LinuxDirectWifiBackend().connect_client(bad_ep)
    with pytest.raises(DirectWifiError):
        await MacOSDirectWifiBackend().connect_client(bad_ep)

    # Kiểm Node.start_direct_host truyền fingerprint 16 ký tự & gọi stop_host khi lỗi.
    stopped = False

    class _FakeBackend:
        supports_host = True
        supports_client = True

        async def start_host(
            self, *, port: int, device_id_prefix: str = "", cert_fingerprint_prefix: str = ""
        ) -> DirectEndpoint:
            assert len(cert_fingerprint_prefix) >= 16
            return DirectEndpoint(
                ssid="ZCL-TEST",
                passphrase="password123",
                ipv4="192.168.49.1",
                port=port,
                device_id_prefix=device_id_prefix,
                cert_fingerprint_prefix=cert_fingerprint_prefix,
            )

        async def stop_host(self) -> None:
            nonlocal stopped
            stopped = True

        async def connect_client(self, endpoint: DirectEndpoint) -> bool:
            return True

        async def disconnect_client(self) -> None:
            return None

    node = Node(tmp_path / "direct_node", port=0, mdns=None)
    async with node:
        node._direct_mode = DirectModeController(backend=_FakeBackend())
        ep = await node.start_direct_host()
        assert len(ep.cert_fingerprint_prefix) == 16
        await node.stop_direct_mode()
        assert stopped is True


@pytest.mark.asyncio
async def test_bug_h04_h05_sync_blocks_ads_con_excludes_dos_and_no_resurrect(tmp_path: Path) -> None:
    """BUG-H04 & BUG-H05: chặn ADS/`:`/`CON`, chặn pull/chunk tệp loại trừ, chặn DoS RAM và chống hồi sinh."""
    with pytest.raises(ValueError):
        normalize_sync_rel_path("sub/a.txt:ads")
    with pytest.raises(ValueError):
        normalize_sync_rel_path("CON")
    with pytest.raises(ValueError):
        normalize_sync_rel_path("sub/NUL.txt")

    sync_dir = tmp_path / "sync_dir"
    sync_dir.mkdir()
    (sync_dir / ".env").write_text("SECRET=1", encoding="utf-8")
    (sync_dir / "ok.txt").write_text("hello", encoding="utf-8")

    sent: list[tuple[str, object]] = []

    async def fake_send(peer_id: str, msg: object) -> None:
        sent.append((peer_id, msg))

    executor = DiskExecutor()
    svc = FolderSyncService(
        executor=executor,
        state_dir=tmp_path / "cfg",
        is_connected=lambda _: True,
        send_control=fake_send,
        get_peer_name=lambda _: "PeerB",
    )
    rule = SyncPairRule(
        id="r1",
        name="Work",
        local_dir=str(sync_dir),
        peer_device_id=_DEV_B,
        sync_deletes=False,
        exclude_patterns=("*.secret",),
    )
    svc.set_rules([rule])
    try:
        # Không đẩy tệp ẩn `.env` dù peer gửi `SyncPullReq` trực tiếp!
        await svc._handle_pull_req(_DEV_B, SyncPullReq(rule_id="r1", rel_paths=(".env", "ok.txt")))
        pushed_paths = [m.rel_path for _, m in sent if isinstance(m, SyncFileChunk)]
        assert ".env" not in pushed_paths
        assert "ok.txt" in pushed_paths

        # Không nhận tệp loại trừ `.env` qua `SyncFileChunk`.
        payload = b"hacked"
        chunk = SyncFileChunk(
            rule_id="r1",
            rel_path=".env",
            seq=0,
            total=1,
            sha256=hashlib.sha256(payload).hexdigest(),
            mtime_ns=0,
            data_b64=base64.b64encode(payload).decode("ascii"),
        )
        await svc._handle_file_chunk(_DEV_B, chunk)
        assert (sync_dir / ".env").read_text(encoding="utf-8") == "SECRET=1"

        # Mất kết nối dọn sạch `_incoming_chunks`.
        partial = SyncFileChunk(
            rule_id="r1",
            rel_path="partial.bin",
            seq=0,
            total=2,
            sha256="0" * 64,
            mtime_ns=0,
            data_b64=base64.b64encode(b"part0").decode("ascii"),
        )
        await svc._handle_file_chunk(_DEV_B, partial)
        assert len(svc._incoming_chunks) == 1
        svc.on_peer_disconnected(_DEV_B)
        assert len(svc._incoming_chunks) == 0
        assert svc._incoming_total_bytes == 0

        # Kiểm Node không lồng đôi `sync_state/sync_state`.
        assert svc._state_store._dir == tmp_path / "cfg" / "sync_state"
    finally:
        await svc.stop()
        executor.shutdown()


@pytest.mark.asyncio
async def test_bug_h06_relay_broker_offline_no_stick_and_unpair_drop() -> None:
    """BUG-H06: `queue_if_offline=False` không kẹt RAM, `set_trusted` dọn RAM và tách `seq` theo peer."""
    broker = LanRelayBroker(
        self_device_id="dev-r",
        trusted_device_ids={"dev-a", "dev-b", "dev-c"},
        max_total_bytes=64 * 1024,
        max_route_bytes=64 * 1024,
    )
    ep_a = RelayPeerEndpoint(device_id="dev-a", fingerprint_hex="11" * 32)
    env_b = ep_a.pack_chunks(
        route_id="shared-route", dst_device_id="dev-b", dst_fingerprint_hex="22" * 32, data=b"x" * 1000
    )[0]
    env_c = ep_a.pack_chunks(
        route_id="shared-route", dst_device_id="dev-c", dst_fingerprint_hex="33" * 32, data=b"y" * 1000
    )[0]
    # Tách khóa seq theo `(peer_id, route_id)`: cả hai đều bắt đầu từ seq=0!
    assert env_b.seq == 0 and env_c.seq == 0

    # `queue_if_offline=False`: peer offline trả False ngay, không giữ byte nào trong RAM.
    assert await broker.handle_incoming(env_b, queue_if_offline=False) is False
    assert broker.buffered_bytes == 0

    # Khi nạp buffer (queue_if_offline=True) rồi unpair `dev-b`, RAM xả về 0 ngay.
    assert await broker.handle_incoming(env_b, queue_if_offline=True) is False
    assert broker.buffered_bytes > 0
    broker.set_trusted_device_ids({"dev-a", "dev-c"})
    assert broker.buffered_bytes == 0

    # Chặn `src == self` và `src == dst`.
    self_env = RelayEnvelope("r", "dev-r", "dev-c", 2, 0, b"\x00" * 12, b"\x00" * 20)
    with pytest.raises(RelayError):
        await broker.handle_incoming(self_env)
    loop_env = RelayEnvelope("r", "dev-a", "dev-a", 2, 0, b"\x00" * 12, b"\x00" * 20)
    with pytest.raises(RelayError):
        await broker.handle_incoming(loop_env)


def test_bug_h07_admission_gate_groups_ipv6_by_64() -> None:
    """BUG-H07: `AdmissionGate` gom IPv6 cùng `/64` vào 1 bucket, chặn lách giới hạn bằng SLAAC."""
    gate = AdmissionGate()
    admitted = 0
    refused = 0
    for i in range(1, 25):
        res = gate.admit(f"fe80::{i:x}", now=1.0)
        if isinstance(res, Ticket):
            admitted += 1
        else:
            assert isinstance(res, Refusal)
            refused += 1
    assert refused > 0
    assert admitted <= 8


@pytest.mark.asyncio
async def test_bug_m08_m09_m11_m12_ipc_unpair_pinned_adb_stealth(tmp_path: Path) -> None:
    """BUG-M08, M09, M11, M12: IPC `[]`/`rule_id=""`, unpair dọn sync, pinned đa cổng, ADB & stealth."""
    # BUG-M12 stealth NaN/Inf
    with pytest.raises(ValueError):
        epoch_for_timestamp(math.nan)
    with pytest.raises(ValueError):
        epoch_for_timestamp(math.inf)

    # BUG-M12 ADB remove cũ khi đổi cổng
    calls: list[list[str]] = []

    async def fake_runner(args, timeout):
        calls.append(list(args))
        if "forward" in args and "--remove" not in args:
            return (0, "50123\n", "")
        return (0, "", "")

    adb = AdbTunnelManager(adb_path="adb", runner=fake_runner)
    await adb.ensure_forward("SER1", remote_port=47474)
    await adb.ensure_forward("SER1", remote_port=47475)
    assert any("--remove" in c and "tcp:50123" in c for c in calls)

    # BUG-M11 LinkTracker.set_pinned giữ nhiều cổng & tự thử lại sau UNREACHABLE
    tracker = LinkTracker(_DEV_A)
    tracker.trusted_changed([_DEV_B], 1.0)
    rem_acts = tracker.remember(_DEV_B, "192.168.1.10", 47474, 1.0)
    if rem_acts:
        tracker.connect_finished(_DEV_B, rem_acts[0].attempt_id, ConnectResult.UNREACHABLE, None, 1.5)
    acts = tracker.set_pinned(_DEV_B, [("10.0.0.2", 47474), ("10.0.0.3", 48000)], 2.0)
    assert len(acts) == 1
    tracker.connect_finished(_DEV_B, acts[0].attempt_id, ConnectResult.UNREACHABLE, None, 3.0)
    # Vẫn có lịch thử lại (`next_wakeup`) và chuyển sang cổng thứ 2!
    wake = tracker.next_wakeup()
    assert wake is not None
    acts2 = tracker.tick(wake)
    assert any(getattr(a, "port", None) == 48000 for a in acts2)
    tracker.set_pinned(_DEV_B, [], wake + 1.0)
    assert tracker._devices[_DEV_B].pinned == ()

    # BUG-M08 IPC `[]` không crash & `sync_remove` với `rule_id=""` không xóa nhầm quy tắc duy nhất
    # BUG-M09 unpair xóa `sync_pairs` & `floating_bubble_device`
    dir_n = tmp_path / "node_ipc"
    dir_p = tmp_path / "peer_ipc"
    id_p = load_or_create_identity(dir_p)
    load_or_create_identity(dir_n)
    TrustStore.load(dir_n).add(peer_cert_from_pem(id_p.cert_pem()), "PeerP")
    sync_dir = tmp_path / "sync_p"
    sync_dir.mkdir()
    pair = SyncPairRule(id="only-rule", name="Only", local_dir=str(sync_dir), peer_device_id=id_p.device_id)
    Settings(sync_pairs=(pair,), floating_bubble_device=id_p.device_id).save(dir_n)

    node = Node(dir_n, port=0, mdns=None, enable_ipc=True)
    async with node:
        ipc_info = read_ipc_info(dir_n)
        assert ipc_info is not None
        reader, writer = await asyncio.open_connection("127.0.0.1", ipc_info.port)
        try:
            writer.write(json.dumps({"auth": ipc_info.token}).encode() + b"\n")
            await writer.drain()
            auth_resp = json.loads((await reader.readline()).decode())
            assert auth_resp["status"] == "ok"

            # Gửi JSON list `[]` -> nhận lỗi `invalid_request`, kết nối vẫn sống!
            writer.write(b"[]\n")
            await writer.drain()
            resp_list = json.loads((await reader.readline()).decode())
            assert resp_list["error"] == "invalid_request"

            # Gửi `sync_remove` với `rule_id=""` -> trả `invalid_rule_id`, KHÔNG xóa `only-rule`!
            writer.write(json.dumps({"command": "sync_remove", "rule_id": ""}).encode() + b"\n")
            await writer.drain()
            resp_rm = json.loads((await reader.readline()).decode())
            assert resp_rm["error"] == "invalid_rule_id"
            assert len(node.settings.sync_pairs) == 1
        finally:
            writer.close()
            await writer.wait_closed()

        # BUG-M09: unpair dọn sạch sync_pairs & floating_bubble_device và đồng bộ FolderSyncService!
        await node.unpair(id_p.device_id)
        assert node.settings.sync_pairs == ()
        assert node.settings.floating_bubble_device is None
        assert node._folder_sync is not None and node._folder_sync.rules() == ()
