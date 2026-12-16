"""Kiểm thử tích hợp cho `stream-v1` (Pha 4) và `multi-stream-v1` (Pha 5)."""

from __future__ import annotations

import asyncio
import hashlib
import os

import pytest
from support import wait_until

from teleport.app import transfers as app_transfers
from teleport.app.transfers import TransferResult
from teleport.core import transfer as core_transfer
from teleport.core.blocks import BLOCK_SIZE
from teleport.core.messages import DataOpen, DataStreamOpen

pytestmark = [
    pytest.mark.usefixtures("no_leaks"),
    pytest.mark.filterwarnings("error::ResourceWarning"),
    pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning"),
]


def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(256 * 1024):
            h.update(chunk)
    return h.hexdigest()


@pytest.mark.integration
async def test_stream_v1_reuses_single_tls_connection_for_many_small_files(transfer_nodes, monkeypatch):
    """Gửi 24 file nhỏ: chỉ mở đúng 1 kết nối `DataStreamOpen` thay vì 24 bắt tay TLS 1.3."""
    openings: list[object] = []
    orig_open_data = app_transfers.open_data

    async def spy_open_data(*args, **kwargs):
        openings.append(args[5])
        return await orig_open_data(*args, **kwargs)

    monkeypatch.setattr(app_transfers, "open_data", spy_open_data)

    net = await transfer_nodes()
    net.A.node.set_create_subfolder(False)
    files = []
    expected: dict[str, str] = {}
    for i in range(24):
        p = net.src / f"item_{i:03d}.bin"
        data = os.urandom(4096 + (i % 7) * 1024) if i % 10 != 0 else b""
        p.write_bytes(data)
        files.append(p)
        expected[p.name] = hashlib.sha256(data).hexdigest()

    key = await net.B.transfers.send(net.A.id, files)
    fin_a = await net.A.trec.wait_finished(key.transfer_id, 60)
    fin_b = await net.B.trec.wait_finished(key.transfer_id, 60)
    assert fin_a.result is TransferResult.DONE
    assert fin_b.result is TransferResult.DONE

    stream_opens = [o for o in openings if isinstance(o, DataStreamOpen)]
    legacy_opens = [o for o in openings if isinstance(o, DataOpen)]
    assert len(stream_opens) == 1, f"kỳ vọng đúng 1 kết nối DataStreamOpen, thực tế: {stream_opens}"
    assert legacy_opens == []

    for name, want_sha in expected.items():
        got_path = net.receive_dir / name
        assert got_path.is_file(), f"thiếu file {name}"
        assert _sha256(got_path) == want_sha
    await wait_until(
        lambda: not net.A.transfers._receipt_tasks and not net.B.transfers._receipt_tasks,
        15,
        "biên lai chưa ghi xong",
    )


@pytest.mark.integration
async def test_stream_v1_legacy_fallback_when_peer_lacks_capability(transfer_nodes, monkeypatch):
    """Tắt `stream_enabled` ở một phía: tự động rơi về `DataOpen` (0x02) tuần tự không lỗi."""
    openings: list[object] = []
    orig_open_data = app_transfers.open_data

    async def spy_open_data(*args, **kwargs):
        openings.append(args[5])
        return await orig_open_data(*args, **kwargs)

    monkeypatch.setattr(app_transfers, "open_data", spy_open_data)

    net = await transfer_nodes()
    net.A.node.set_create_subfolder(False)
    net.A.transfers._engine._stream_enabled = False
    net.B.transfers._engine._stream_enabled = False

    files = []
    for i in range(4):
        p = net.src / f"legacy_{i}.bin"
        p.write_bytes(bytes([65 + i]) * 8192)
        files.append(p)

    key = await net.B.transfers.send(net.A.id, files)
    fin_a = await net.A.trec.wait_finished(key.transfer_id, 30)
    fin_b = await net.B.trec.wait_finished(key.transfer_id, 30)
    assert fin_a.result is TransferResult.DONE
    assert fin_b.result is TransferResult.DONE
    assert all(isinstance(o, DataOpen) for o in openings)
    assert len(openings) == 4


@pytest.mark.integration
async def test_stream_v1_unpair_aborts_persistent_stream_immediately(transfer_nodes):
    """Hủy ghép đôi giữa chừng cắt ngay luồng dữ liệu bền vững và kết thúc UNPAIRED."""
    net = await transfer_nodes()
    net.A.node.set_create_subfolder(False)
    net.B.transfers.rate_limit = 512 * 1024  # kìm tốc độ để kịp hủy giữa chừng

    big = net.src / "unpair_me.bin"
    big.write_bytes(b"U" * (8 * BLOCK_SIZE))

    key = await net.B.transfers.send(net.A.id, [big])
    await wait_until(
        lambda: bool(net.B.transfers._stream_sends) or bool(net.A.transfers._stream_recvs),
        10,
        "luồng stream-v1 chưa mở",
    )
    await net.A.node.unpair(net.B.id)
    fin_a = await net.A.trec.wait_finished(key.transfer_id, 15)
    assert fin_a.result is TransferResult.UNPAIRED
    assert not net.A.transfers._stream_recvs


@pytest.mark.integration
@pytest.mark.real_admission_limits
async def test_multi_stream_v1_parallel_streams_respect_admission_and_sequential_disk(
    transfer_nodes, monkeypatch
):
    """Đa luồng TCP (K=3) truyền file lớn qua `AdmissionGate` thật, ghi đĩa tuần tự không gap."""
    monkeypatch.setattr(core_transfer, "MULTI_STREAM_MIN_BYTES", 4 * BLOCK_SIZE)
    monkeypatch.setattr(core_transfer, "MULTI_STREAM_LARGE_BYTES", 12 * BLOCK_SIZE)
    monkeypatch.setattr(core_transfer, "STREAM_OPEN_STAGGER", 0.05)

    # Cập nhật hằng đã import trong `transfer_stream` / `transfers_stream`
    from teleport.app import transfers_stream
    from teleport.core import transfer_stream

    monkeypatch.setattr(transfer_stream, "MULTI_STREAM_MIN_BYTES", 4 * BLOCK_SIZE)
    monkeypatch.setattr(transfer_stream, "MULTI_STREAM_LARGE_BYTES", 12 * BLOCK_SIZE)
    monkeypatch.setattr(transfers_stream, "STREAM_OPEN_STAGGER", 0.05)

    opened_ids: list[int] = []
    orig_open_data = app_transfers.open_data

    async def spy_open_data(*args, **kwargs):
        opening = args[5]
        if isinstance(opening, DataStreamOpen):
            opened_ids.append(opening.stream_id)
        return await orig_open_data(*args, **kwargs)

    monkeypatch.setattr(app_transfers, "open_data", spy_open_data)

    net = await transfer_nodes()
    net.A.node.set_create_subfolder(False)

    # 16 MiB file (>= 12 MiB -> yêu cầu K=3 luồng TCP song song)
    data = os.urandom(16 * BLOCK_SIZE + 777)
    big = net.src / "multi_stream_16m.bin"
    big.write_bytes(data)
    want_sha = hashlib.sha256(data).hexdigest()

    key = await net.B.transfers.send(net.A.id, [big])
    fin_a = await net.A.trec.wait_finished(key.transfer_id, 60)
    fin_b = await net.B.trec.wait_finished(key.transfer_id, 60)
    assert fin_a.result is TransferResult.DONE
    assert fin_b.result is TransferResult.DONE
    assert 0 in opened_ids
    assert len(set(opened_ids)) >= 2, f"phải mở nhiều luồng song song, thực tế: {opened_ids}"
    assert _sha256(net.receive_dir / "multi_stream_16m.bin") == want_sha
    await wait_until(
        lambda: not net.A.transfers._receipt_tasks and not net.B.transfers._receipt_tasks,
        15,
        "biên lai chưa ghi xong",
    )


@pytest.mark.integration
async def test_multi_stream_v1_recovers_when_secondary_stream_aborts_mid_transfer(
    transfer_nodes, monkeypatch
):
    """Cắt đột ngột luồng phụ giữa chừng: lượt đa luồng vẫn hoàn tất trọn vẹn 100% SHA-256."""
    from teleport.app import transfers_stream
    from teleport.core import transfer_stream

    monkeypatch.setattr(transfer_stream, "MULTI_STREAM_MIN_BYTES", 4 * BLOCK_SIZE)
    monkeypatch.setattr(transfers_stream, "STREAM_OPEN_STAGGER", 0.02)

    net = await transfer_nodes()
    net.A.node.set_create_subfolder(False)
    data = os.urandom(10 * BLOCK_SIZE + 123)
    big = net.src / "recover_stream.bin"
    big.write_bytes(data)
    want_sha = hashlib.sha256(data).hexdigest()

    key = await net.B.transfers.send(net.A.id, [big])

    async def kill_secondary() -> None:
        for _ in range(100):
            sess = net.A.transfers._stream_recvs.get((net.B.id, key.transfer_id))
            if sess is not None and 1 in sess.conns:
                sess.conns[1].abort()
                return
            await asyncio.sleep(0.01)

    killer = asyncio.create_task(kill_secondary())
    try:
        fin_a = await net.A.trec.wait_finished(key.transfer_id, 45)
        fin_b = await net.B.trec.wait_finished(key.transfer_id, 45)
    finally:
        await killer
    assert fin_a.result is TransferResult.DONE
    assert fin_b.result is TransferResult.DONE
    assert _sha256(net.receive_dir / "recover_stream.bin") == want_sha
    await wait_until(
        lambda: not net.A.transfers._receipt_tasks and not net.B.transfers._receipt_tasks,
        15,
        "biên lai chưa ghi xong",
    )


@pytest.mark.integration
async def test_stream_v1_does_not_idle_timeout_while_disk_finalizes_small_files(transfer_nodes, monkeypatch):
    """Đĩa bên nhận chốt file chậm hơn `IDLE_TIMEOUT`: không cắt nhầm `stream-v1` khi hết khối chờ."""
    import time

    from teleport.app import storage
    from teleport.net import connection

    monkeypatch.setattr(connection, "IDLE_TIMEOUT", 0.25)

    real_finalize = storage.ReceiveDir.finalize

    def slow_finalize(self_rd, part, name, *args, **kwargs):
        time.sleep(0.06)
        return real_finalize(self_rd, part, name, *args, **kwargs)

    monkeypatch.setattr(storage.ReceiveDir, "finalize", slow_finalize)

    openings: list[object] = []
    orig_open_data = app_transfers.open_data

    async def spy_open_data(*args, **kwargs):
        openings.append(args[5])
        return await orig_open_data(*args, **kwargs)

    monkeypatch.setattr(app_transfers, "open_data", spy_open_data)

    net = await transfer_nodes(client="sender")
    net.A.node.set_create_subfolder(False)
    files = []
    expected: dict[str, str] = {}
    for i in range(12):
        p = net.src / f"slow_{i:02d}.bin"
        data = os.urandom(4096) if i % 5 != 0 else b""
        p.write_bytes(data)
        files.append(p)
        expected[p.name] = hashlib.sha256(data).hexdigest()

    key = await net.B.transfers.send(net.A.id, files)
    fin_a = await net.A.trec.wait_finished(key.transfer_id, 30)
    fin_b = await net.B.trec.wait_finished(key.transfer_id, 30)
    assert fin_a.result is TransferResult.DONE
    assert fin_b.result is TransferResult.DONE

    stream_opens = [o for o in openings if isinstance(o, DataStreamOpen)]
    assert len(stream_opens) == 1, f"không được mở lại luồng vì IdleTimeout giả: {stream_opens}"
    for name, want_sha in expected.items():
        assert _sha256(net.receive_dir / name) == want_sha
    await wait_until(
        lambda: not net.A.transfers._receipt_tasks and not net.B.transfers._receipt_tasks,
        15,
        "biên lai chưa ghi xong",
    )


@pytest.mark.integration
@pytest.mark.parametrize("client", ["sender", "receiver"])
async def test_stream_v1_recovers_after_primary_stream_drops_between_pipeline_windows(
    transfer_nodes, monkeypatch, client
):
    """Đứt luồng chính `stream-v1` giữa hai cửa sổ pipeline (các file đầu đã đủ khối): không treo."""
    import threading

    from teleport.app import storage

    net = await transfer_nodes(client=client)
    net.A.node.set_create_subfolder(False)

    hold_first = threading.Event()
    entered_first = threading.Event()
    real_finalize = storage.ReceiveDir.finalize

    def gated_finalize(self_rd, part, name, *args, **kwargs):
        if part.file_index == 0 and not entered_first.is_set():
            entered_first.set()
            hold_first.wait(timeout=10.0)
        return real_finalize(self_rd, part, name, *args, **kwargs)

    monkeypatch.setattr(storage.ReceiveDir, "finalize", gated_finalize)

    files = []
    expected: dict[str, str] = {}
    for i in range(14):
        p = net.src / f"drop_{i:02d}.bin"
        data = os.urandom(4096) if i != 0 else b""
        p.write_bytes(data)
        files.append(p)
        expected[p.name] = hashlib.sha256(data).hexdigest()

    key = await net.B.transfers.send(net.A.id, files)
    try:
        await wait_until(entered_first.is_set, 15, "chưa tới finalize file 0")
        # Chờ toàn bộ khối của cửa sổ đầu (file 1..7) đã vào bên nhận, rồi cắt cứng luồng chính 0.
        await wait_until(
            lambda: (
                (sess := net.A.transfers._stream_recvs.get((net.B.id, key.transfer_id))) is not None
                and 0 in sess.conns
                and len(sess.reorders) >= 7
                and all(not rb.missing for rb in sess.reorders.values())
            ),
            15,
            "cửa sổ đầu chưa nhận hết khối",
        )
        sess_a = net.A.transfers._stream_recvs[(net.B.id, key.transfer_id)]
        sess_a.conns[0].abort()
        await wait_until(
            lambda: sess_a.closed or not sess_a.conns,
            10,
            "bên nhận chưa dọn luồng chính bị cắt",
        )
    finally:
        hold_first.set()

    fin_a = await net.A.trec.wait_finished(key.transfer_id, 20)
    fin_b = await net.B.trec.wait_finished(key.transfer_id, 20)
    assert fin_a.result is TransferResult.DONE
    assert fin_b.result is TransferResult.DONE
    for name, want_sha in expected.items():
        assert _sha256(net.receive_dir / name) == want_sha
    await wait_until(
        lambda: not net.A.transfers._receipt_tasks and not net.B.transfers._receipt_tasks,
        15,
        "biên lai chưa ghi xong",
    )
