"""Kiểm thử tối ưu I/O đĩa, cấp phát trước extent, fast_small và debounce delta_index (Pha 2)."""

from __future__ import annotations

import hashlib
import os

import pytest
from support import wait_until

from teleport.app import delta, storage_fs
from teleport.app.storage import ReceiveDir, WriteGapError
from teleport.app.transfers import TransferResult
from teleport.core.blocks import BLOCK_SIZE
from teleport.core.messages import FileEntry, Offer
from teleport.core.resume_state import TransferRecord
from teleport.core.transfer import DELTA_MIN_FILE_SIZE, PrepareDelta, TransferEngine

pytestmark = [
    pytest.mark.usefixtures("no_leaks"),
    pytest.mark.filterwarnings("error::ResourceWarning"),
    pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning"),
]


def test_preallocate_extent_keeps_eof_zero_and_enforces_write_gap(tmp_path):
    """Cấp phát extent cho file > 1 MiB không đổi EOF (`st_size == 0`), vẫn giữ `WriteGapError`."""
    size = 3 * BLOCK_SIZE
    offer = Offer(
        transfer_id="a" * 32,
        block_size=BLOCK_SIZE,
        files=(FileEntry(name="big.bin", size=size, mtime=0),),
    )
    record = TransferRecord(receiver="b" * 32, sender="c" * 32, offer=offer, verified=0, done_at=None)
    rd = ReceiveDir.open(tmp_path)
    try:
        temp = rd.create_temp(offer.transfer_id, record)
        part = temp.create_part(0, size)
        try:
            assert os.stat(part.path).st_size == 0
            with pytest.raises(WriteGapError):
                part.write_at(1, b"x" * BLOCK_SIZE)
            blk = b"A" * BLOCK_SIZE
            part.write_at(0, blk)
            assert os.stat(part.path).st_size == BLOCK_SIZE
        finally:
            part.close()
        rd.remove_temp(temp)
    finally:
        rd.close()


def test_delta_skipped_for_small_files_and_enabled_above_threshold():
    """File <= 1 MiB bỏ qua `PrepareDelta`; file > 1 MiB vẫn phát `PrepareDelta`."""
    me = "1" * 32
    peer = "2" * 32
    engine = TransferEngine(me, receiving=True, delta_enabled=True)
    engine.control_up(peer, 1, False, 1.0)

    small_offer = Offer(
        transfer_id="a" * 32,
        block_size=BLOCK_SIZE,
        files=(FileEntry(name="small.txt", size=BLOCK_SIZE, mtime=1),),
        delta=True,
    )
    engine.message(peer, 1, small_offer, 1.1)
    engine.space_checked(peer, small_offer.transfer_id, 1 << 30, 1 << 40, 1.2)
    actions_small = engine.decide(peer, small_offer.transfer_id, accept=True, now=1.3)
    assert not any(isinstance(a, PrepareDelta) for a in actions_small)

    engine2 = TransferEngine(me, receiving=True, delta_enabled=True)
    engine2.control_up(peer, 1, False, 1.0)
    big_offer = Offer(
        transfer_id="b" * 32,
        block_size=BLOCK_SIZE,
        files=(FileEntry(name="big.bin", size=DELTA_MIN_FILE_SIZE, mtime=1),),
        delta=True,
    )
    engine2.message(peer, 1, big_offer, 1.1)
    engine2.space_checked(peer, big_offer.transfer_id, 1 << 30, 1 << 40, 1.2)
    actions_big = engine2.decide(peer, big_offer.transfer_id, accept=True, now=1.3)
    assert any(isinstance(a, PrepareDelta) for a in actions_big)


@pytest.mark.integration
async def test_delta_index_debounced_on_multi_small_files(transfer_nodes, monkeypatch):
    """Truyền 20 file nhỏ: `delta_index.json` bị debounce (ghi ít hơn nhiều lần so với 20) và đủ mục cuối."""
    save_calls = 0
    orig_save = delta.DeltaIndexStore.save

    def counting_save(self, config_dir):
        nonlocal save_calls
        save_calls += 1
        return orig_save(self, config_dir)

    monkeypatch.setattr(delta.DeltaIndexStore, "save", counting_save)

    net = await transfer_nodes()
    net.A.node.set_create_subfolder(False)
    files = []
    for i in range(20):
        p = net.src / f"f{i:02d}.txt"
        p.write_bytes(f"payload-{i}-".encode() * 64)
        files.append(p)

    key = await net.B.transfers.send(net.A.id, files)
    fin_a = await net.A.trec.wait_finished(key.transfer_id)
    fin_b = await net.B.trec.wait_finished(key.transfer_id)
    assert fin_a.result is TransferResult.DONE
    assert fin_b.result is TransferResult.DONE

    await wait_until(
        lambda: len(delta.DeltaIndexStore.load(net.A.dir).entries()) == 20,
        5,
        "delta_index.json phải lưu đủ 20 file sau khi lượt hoàn tất",
    )
    assert save_calls < 10, f"delta_index.json không được debounce đủ mạnh: gọi {save_calls} lần"
    # Kiểm tra toàn vẹn file đơn lẻ nhận qua fast_small
    sample = net.receive_dir / "f00.txt"
    assert hashlib.sha256(sample.read_bytes()).digest() == hashlib.sha256(files[0].read_bytes()).digest()
    assert storage_fs._preallocate_extent is not None


def test_create_part_routes_preallocate_through_storage_seam(tmp_path, monkeypatch):
    """`create_part` đọc seam `storage._preallocate_extent` lúc dùng để test giả lập file lớn."""
    import teleport.app.storage as storage_mod

    seen: list[int] = []
    monkeypatch.setattr(storage_mod, "_preallocate_extent", lambda fd, size, fs_type: seen.append(size))
    size = 3 * BLOCK_SIZE
    offer = Offer(
        transfer_id="b" * 32,
        block_size=BLOCK_SIZE,
        files=(FileEntry(name="seam.bin", size=size, mtime=0),),
    )
    record = TransferRecord(receiver="1" * 32, sender="2" * 32, offer=offer, verified=0, done_at=None)
    with ReceiveDir.open(tmp_path) as rd:
        temp = rd.create_temp(offer.transfer_id, record)
        part = temp.create_part(0, size)
        try:
            assert seen == [size]
        finally:
            part.close()
        rd.remove_temp(temp)
