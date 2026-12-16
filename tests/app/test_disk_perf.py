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


def test_parallel_hash_blocks_detects_single_byte_flip_and_honors_stop(tmp_path):
    """`_hash_blocks` đa nhân (≥ 16 khối) khớp SHA-256 chuẩn, phát hiện lật 1 byte và dừng khi `stop` bật."""
    import threading

    from teleport.core.blocks import DIGEST_SIZE

    n_blocks = 18
    size = (n_blocks - 1) * BLOCK_SIZE + 12345
    data = os.urandom(size)
    p = tmp_path / "big18.bin"
    p.write_bytes(data)

    expected = bytearray()
    for i in range(n_blocks):
        chunk = data[i * BLOCK_SIZE : (i + 1) * BLOCK_SIZE]
        expected.extend(hashlib.sha256(chunk).digest())

    fd = os.open(p, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        got = storage_fs._hash_blocks(fd, size, n_blocks, None, "test")
        assert got == expected

        # Dừng ngay khi stop Event đã bật
        ev = threading.Event()
        ev.set()
        with pytest.raises(storage_fs.RereadStopped):
            storage_fs._hash_blocks(fd, size, n_blocks, ev, "test")
    finally:
        os.close(fd)

    # Lật 1 byte ở giữa khối 9 -> chỉ khối 9 sai digest
    corrupted = bytearray(data)
    corrupted[9 * BLOCK_SIZE + 42] ^= 0xFF
    p.write_bytes(corrupted)
    fd2 = os.open(p, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        got2 = storage_fs._hash_blocks(fd2, size, n_blocks, None, "test")
        bad = [
            i
            for i in range(n_blocks)
            if got2[i * DIGEST_SIZE : (i + 1) * DIGEST_SIZE]
            != expected[i * DIGEST_SIZE : (i + 1) * DIGEST_SIZE]
        ]
        assert bad == [9]
    finally:
        os.close(fd2)


def test_finalize_small_batch_preserves_o_excl_and_integrity(tmp_path):
    """`finalize_small_batch` ghi bền 10 tệp `fast_small`, giữ `O_EXCL` và cập nhật `verified`."""
    count = 10
    payloads = [os.urandom(4096) for _ in range(count)]
    entries = tuple(
        FileEntry(name=f"b_{i:02d}.bin", size=len(payloads[i]), mtime=1000 + i) for i in range(count)
    )
    offer = Offer(transfer_id="f" * 32, block_size=BLOCK_SIZE, files=entries)
    record = TransferRecord(receiver="1" * 32, sender="2" * 32, offer=offer, verified=0, done_at=None)

    # Tạo sẵn tệp trùng tên b_03.bin để kiểm chống ghi đè O_EXCL
    existing = tmp_path / "b_03.bin"
    existing.write_bytes(b"KEEP_EXISTING")

    with ReceiveDir.open(tmp_path) as rd:
        temp = rd.create_temp(offer.transfer_id, record)
        parts = []
        items = []
        for i in range(count):
            part = temp.create_part(i, len(payloads[i]), fast_small=True)
            part.write_at(0, payloads[i])
            part.commit([(0, hashlib.sha256(payloads[i]).digest())], defer_small_sync=True)
            parts.append(part)
            items.append((part, entries[i].name, entries[i].mtime, ""))
        paths = rd.finalize_small_batch(items)
        assert len(paths) == count
        assert existing.read_bytes() == b"KEEP_EXISTING"
        assert paths[3].name == "b_03 (1).bin"
        for i, out_path in enumerate(paths):
            assert out_path.read_bytes() == payloads[i]
        assert temp.record.verified == count
        assert temp.record.done_at is not None


def test_seed_part_from_basis_with_leading_gap_sparse(tmp_path):
    """Smart Delta sửa phần đầu (khối 0..1 khác, khối 2..3 khớp) vẫn ghi khớp và cho phép điền khe hở."""
    import threading

    size = 4 * BLOCK_SIZE
    basis_blocks = [os.urandom(BLOCK_SIZE) for _ in range(4)]
    basis_path = tmp_path / "basis.bin"
    basis_path.write_bytes(b"".join(basis_blocks))

    offer = Offer(
        transfer_id="e" * 32,
        block_size=BLOCK_SIZE,
        files=(FileEntry(name="delta.bin", size=size, mtime=0),),
    )
    record = TransferRecord(receiver="1" * 32, sender="2" * 32, offer=offer, verified=0, done_at=None)
    matched_hex = {
        2: hashlib.sha256(basis_blocks[2]).hexdigest(),
        3: hashlib.sha256(basis_blocks[3]).hexdigest(),
    }
    with ReceiveDir.open(tmp_path / "recv") as rd:
        temp = rd.create_temp(offer.transfer_id, record)
        part = temp.create_part(0, size)
        try:
            committed, part_blocks = delta.seed_part_from_basis(
                part, basis_path, size, matched_hex, threading.Event()
            )
            assert [idx for idx, _ in committed] == [2, 3]
            assert part_blocks == 4
            # Mạng ghi bù 2 khối đầu bị sửa
            new0, new1 = os.urandom(BLOCK_SIZE), os.urandom(BLOCK_SIZE)
            part.write_at(0, new0)
            part.write_at(1, new1)
            part.commit([(0, hashlib.sha256(new0).digest()), (1, hashlib.sha256(new1).digest())])
            digests = part.reread()
            expected_all = b"".join(
                hashlib.sha256(b).digest() for b in (new0, new1, basis_blocks[2], basis_blocks[3])
            )
            assert bytes(digests) == expected_all
        finally:
            part.close()
        rd.remove_temp(temp)


def test_read_small_file_once_returns_immutable_bytes_and_detects_change(tmp_path):
    """`read_small_file_once` trả `bytes` bất biến khớp SHA-256 và báo `SourceChanged` khi file thay đổi."""
    from teleport.app import sources

    p = tmp_path / "tiny.bin"
    raw = os.urandom(8192)
    p.write_bytes(raw)
    [src] = sources.prepare_sources([p])
    data, digest = sources.read_small_file_once(src.path, src.entry)
    assert type(data) is bytes
    assert data == raw
    assert digest == hashlib.sha256(raw).digest()

    p.write_bytes(raw + b"!")
    with pytest.raises(sources.SourceChanged):
        sources.read_small_file_once(src.path, src.entry)
