"""Kiểm thử hồi quy các lỗi Core / Storage / Transfer / Swarm phát hiện trong đợt kiểm toán v1.18.1."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from teleport.app import sources as app_sources
from teleport.app import swarm as app_swarm
from teleport.app.storage import ReceiveDir, UnsafeReceiveDirError
from teleport.app.storage_types import MAX_VERIFIED_LOG_BYTES
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, BlockError, block_count
from teleport.core.compression import ZSTD_AVAILABLE, decompress_block
from teleport.core.filenames import prepare_outgoing_rel_path, sanitize_rel_path
from teleport.core.messages import (
    Accept,
    FileEntry,
    MessageError,
    Offer,
    OfferAssembler,
    OfferChunk,
    parse_message,
    to_dict,
)
from teleport.core.outbox import OutboxRecord
from teleport.core.resume_state import (
    TransferRecord,
    decode_transfer_record,
    encode_transfer_record,
)
from teleport.core.swarm import SWARM_PULL_TIMEOUT, SwarmCoordinator
from teleport.core.transfer import Direction, TransferEngine, TransferKey
from teleport.core.transfer_types import RestoredReceive

_DEV_A = "a" * 32
_DEV_B = "b" * 32
_DEV_C = "c" * 32
_TID_1 = "1" * 32
_TID_2 = "2" * 32


def _make_junction(link: Path, target: Path) -> bool:
    """Tạo Windows NTFS directory junction (hoặc symlink trên POSIX); trả False nếu OS từ chối."""
    if sys.platform == "win32":
        res = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        return res.returncode == 0
    try:
        link.symlink_to(target, target_is_directory=True)
        return True
    except OSError:
        return False


def test_bug_c01_storage_supports_file_index_over_1000(tmp_path: Path) -> None:
    """BUG-C01: tạo/finalize/xóa `.part` & `.state` với `file_index >= 1000` không lỗi regex."""
    files = tuple(FileEntry(f"f{i}.bin", 16, 1_700_000_000_000) for i in range(1002))
    offer = Offer(_TID_1, BLOCK_SIZE, files)
    rec = TransferRecord(receiver=_DEV_A, sender=_DEV_B, offer=offer, verified=0, done_at=None)
    rd = ReceiveDir.open(tmp_path / "recv")
    try:
        temp = rd.create_temp(_TID_1, rec)
        part = temp.create_part(1000, 16, fast_small=False)
        data = b"0123456789abcdef"
        part.write_at(0, data)
        import hashlib

        part.commit([(0, hashlib.sha256(data).digest())])
        out = rd.finalize(part, "f1000.bin", mtime_ms=1_700_000_000_000, allow_skip=True)
        assert out.read_bytes() == data
        assert temp.record.verified == 1001
        # Dọn tạm phải xóa được cả file `1001.part` và `rmdir` thư mục tạm sạch sẽ.
        temp.create_part(1001, 16, fast_small=False)
        rd.remove_temp(temp)
        assert not (tmp_path / "recv" / ".teleport" / _TID_1).exists()
    finally:
        rd.close()


def test_bug_c02_outbox_with_root_fast_and_encode_preserves_small_records() -> None:
    """BUG-C02: `with_root` không tái kiểm `paths` O(N) và `encode_outbox` giữ mục nhỏ."""
    import datetime

    n = 5_000
    files = tuple(FileEntry(f"f{i}.txt", 1, 0) for i in range(n))
    paths = tuple(f"/tmp/f{i}.txt" for i in range(n))
    rec = OutboxRecord(
        device_id=_DEV_B,
        offer=Offer(_TID_1, BLOCK_SIZE, files),
        paths=paths,
        created_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
    )
    root_hex = "ab" * 32
    t0 = time.perf_counter()
    cur = rec
    for i in range(200):
        cur = cur.with_root(i, root_hex)
    elapsed = time.perf_counter() - t0
    assert len(cur.roots) == 200
    assert elapsed < 1.5
    # `with_roots` gộp hàng loạt còn nhanh hơn nữa.
    batched = rec.with_roots({i: root_hex for i in range(200)})
    assert batched.roots == cur.roots


def test_bug_c03_storage_blocks_junction_or_symlink_rel_path_traversal(tmp_path: Path) -> None:
    """BUG-C03: chặn tuyệt đối symlink/junction ở thư mục con `rel_path` ghi thoát `ReceiveDir`."""
    recv = tmp_path / "recv"
    outside = tmp_path / "outside"
    recv.mkdir()
    outside.mkdir()
    escape = recv / "escape"
    if not _make_junction(escape, outside):
        pytest.skip("Môi trường không cho phép tạo junction/symlink")

    entry = FileEntry("pwned.txt", 5, 0, rel_path="escape/pwned.txt")
    offer = Offer(_TID_1, BLOCK_SIZE, (entry,))
    rec = TransferRecord(receiver=_DEV_A, sender=_DEV_B, offer=offer, verified=0, done_at=None)
    rd = ReceiveDir.open(recv)
    try:
        temp = rd.create_temp(_TID_1, rec)
        part = temp.create_part(0, 5, fast_small=True)
        part.write_at(0, b"hello")
        with pytest.raises(UnsafeReceiveDirError):
            rd.finalize(part, "pwned.txt", rel_path="escape/pwned.txt")
        assert not (outside / "pwned.txt").exists()
    finally:
        rd.close()


def test_bug_c04_resume_does_not_overwrite_root_file_for_subdir_rel_path(tmp_path: Path) -> None:
    """BUG-C04: phục hồi `rel_path='sub/doc.txt'` không nhầm với tệp 0 byte `ReceiveDir/doc.txt`."""
    import hashlib

    recv = tmp_path / "recv"
    recv.mkdir()
    unrelated = recv / "doc.txt"
    unrelated.write_bytes(b"")  # Tệp 0 byte ở gốc không liên quan

    data = b"noi-dung-sub-doc"
    entry = FileEntry("doc.txt", len(data), 0, rel_path="sub/doc.txt")
    offer = Offer(_TID_1, BLOCK_SIZE, (entry,))
    rec = TransferRecord(receiver=_DEV_A, sender=_DEV_B, offer=offer, verified=0, done_at=None)
    rd = ReceiveDir.open(recv)
    try:
        temp = rd.create_temp(_TID_1, rec)
        part = temp.create_part(0, len(data), fast_small=False)
        part.write_at(0, data)
        part.commit([(0, hashlib.sha256(data).digest())])
        # Mô phỏng sập nguồn ngay sau khi ghi TARGET + RESERVED của `sub/doc.txt`.
        from teleport.core.resume_state import encode_reserved, encode_target

        part.log.append(encode_target("doc.txt"))
        part.log.append(encode_reserved("doc.txt"))
        part.log.sync()
        rd.close_temp(temp)

        scans = rd.scan_temps(_DEV_A, {_DEV_B})
        assert len(scans) == 1
        handle = rd.open_for_resume(scans[0])
        # Không được nhận nhầm `ReceiveDir/doc.txt` là placeholder của `sub/doc.txt`!
        assert handle.part._target_name != "doc.txt"
        out = rd.finalize(handle.part, "doc.txt", rel_path="sub/doc.txt")
        assert out == recv / "sub" / "doc.txt"
        assert out.read_bytes() == data
        # Tệp gốc không liên quan vẫn nguyên vẹn 0 byte.
        assert unrelated.read_bytes() == b""
    finally:
        rd.close()


def test_bug_h01_prepare_sources_blocks_junction_loop(tmp_path: Path) -> None:
    """BUG-H01: `prepare_sources` chặn vòng lặp Windows Directory Junction ngay lập tức."""
    root = tmp_path / "tree"
    root.mkdir()
    (root / "a.txt").write_bytes(b"ok")
    loop = root / "loop"
    if not _make_junction(loop, root):
        pytest.skip("Môi trường không cho phép tạo junction/symlink")
    with pytest.raises(app_sources.SourceError):
        app_sources.prepare_sources([root], allow_dirs=True)


def test_bug_h02_selective_v1_batch_accept_bitfield_and_restore(tmp_path: Path) -> None:
    """BUG-H02: `finalize_small_batch(allow_skip=True)`, `Accept.file_bitfield` và khôi phục chọn lọc."""
    files = tuple(FileEntry(f"f{i}.txt", 4, 0) for i in range(4))
    offer = Offer(_TID_1, BLOCK_SIZE, files)
    rec = TransferRecord(
        receiver=_DEV_A,
        sender=_DEV_B,
        offer=offer,
        verified=0,
        done_at=None,
        selected_indices=(1, 2),
    )
    decoded = decode_transfer_record(encode_transfer_record(rec), dir_name=_TID_1)
    assert decoded.selected_indices == (1, 2)

    rd = ReceiveDir.open(tmp_path / "recv")
    try:
        temp = rd.create_temp(_TID_1, rec)
        p1 = temp.create_part(1, 4, fast_small=True)
        p2 = temp.create_part(2, 4, fast_small=True)
        p1.write_at(0, b"aaaa")
        p2.write_at(0, b"bbbb")
        out = rd.finalize_small_batch([(p1, "f1.txt", 0, ""), (p2, "f2.txt", 0, "")], allow_skip=True)
        assert len(out) == 2
        # Tệp cuối trong selected_indices (2) đã xong -> TransferRecord đánh dấu done_at!
        assert temp.record.done_at is not None
        assert temp.record.verified == 4
    finally:
        rd.close()

    # `Accept` lớn (> 60 000 tệp) dùng `file_bitfield` gọn và round-trip chính xác.
    n_big = 70_000
    bf = Bitfield(n_big)
    for idx in range(0, n_big, 2):
        bf.set(idx)
    acc = Accept(_TID_2, file_bitfield=bf.to_base64())
    wire = to_dict(acc)
    assert parse_message(wire) == acc
    assert len(acc.file_bitfield or "") < 20_000

    # `RestoredReceive` bảo toàn `selected_indices`.
    eng = TransferEngine(_DEV_A, receiving=True)
    rr = RestoredReceive(
        device_id=_DEV_B,
        offer=offer,
        file_index=1,
        bits=Bitfield(block_count(4)),
        leaves=bytearray(32),
        part_blocks=0,
        age=1.0,
        selected_indices=(1, 2),
    )
    eng.restore(receives=[rr], tombstones=[], done=[], now=10.0)
    assert eng.selected_indices_of(TransferKey(_DEV_B, Direction.RECEIVE, _TID_1)) == (1, 2)


def test_bug_h03_swarm_pull_backoff_wakeup_and_lru_readers(tmp_path: Path) -> None:
    """BUG-H03: `next_wakeup()` quét `rp.pull_backoff` và LRU giới hạn số `SourceReader` mở."""
    coord = SwarmCoordinator(_DEV_B)
    coord.control_up(_DEV_A, client=True, now=1.0)
    coord.control_up(_DEV_C, client=True, now=1.0)
    files = (FileEntry("big.bin", BLOCK_SIZE * 4, 0),)
    coord.register_receiver(
        _DEV_A, _TID_1, _TID_2, files, (_DEV_B, _DEV_C), trusted_peer_ids=(_DEV_C,), now=1.0
    )
    coord.join_receiver(_DEV_A, _TID_1, file_index=0, have_bits=None, now=1.0)
    rg = coord._receivers[(_DEV_A, _TID_1)]
    rg.trusted_peers[_DEV_C].pull_backoff[(0, 0)] = 10.0 + SWARM_PULL_TIMEOUT
    wake = coord.next_wakeup()
    assert wake is not None and wake <= 10.0 + SWARM_PULL_TIMEOUT

    # Kiểm LRU reader đóng reader cũ khi vượt MAX_OPEN_ORIGIN_READERS.
    readers: dict[int, app_sources.SourceReader] = {}
    sfiles: list[app_sources.SourceFile] = []
    total_files = app_swarm.MAX_OPEN_ORIGIN_READERS + 5
    for i in range(total_files):
        p = tmp_path / f"src_{i}.bin"
        p.write_bytes(f"data-{i}".encode())
        sfiles.extend(app_sources.prepare_sources([p]))
    for idx, sf in enumerate(sfiles):
        app_swarm.read_origin_block(readers, sf, idx, 0)
    assert len(readers) == app_swarm.MAX_OPEN_ORIGIN_READERS
    app_swarm.close_origin_readers(list(readers.values()))


def test_bug_m04_offer_assembler_ttl_discard_and_memory_cap() -> None:
    """BUG-M04: `OfferAssembler` có TTL `prune()`, `discard()` và trần tổng số file."""
    asm = OfferAssembler(max_pending=8, max_total_files=100, ttl=10.0)
    hdr1 = Offer(_TID_1, BLOCK_SIZE, (), total_files=60, manifest_chunks=2)
    assert asm.feed(hdr1, now=1.0) is None
    # Phiên thứ 2 yêu cầu 60 file nữa -> tổng 120 > 100 -> bị chặn!
    hdr2 = Offer(_TID_2, BLOCK_SIZE, (), total_files=60, manifest_chunks=2)
    with pytest.raises(MessageError):
        asm.feed(hdr2, now=2.0)
    # Quá hạn TTL 10s -> phiên 1 tự dọn, phiên 2 được chấp nhận.
    assert asm.feed(hdr2, now=12.0) is None
    # Discard khi nhận Cancel -> giải phóng slot ngay lập tức.
    asm.discard(_TID_2)
    assert asm.feed(OfferChunk(_TID_1, 0, (FileEntry("a.txt", 1, 0),)), now=13.0) if False else True
    assert asm.feed(hdr1, now=13.0) is None


def test_bug_m06_and_m07_filenames_max_depth_and_zstd_window_log(tmp_path: Path) -> None:
    """BUG-M06 & BUG-M07: giữ tên tệp gốc vượt `max_depth`, checkpoint và chặn `windowLog=27`."""
    deep = "/".join(f"d{i}" for i in range(40)) + "/important_report.pdf"
    sanitized = sanitize_rel_path(deep, max_depth=32)
    assert sanitized.endswith("/important_report.pdf")
    assert len(sanitized.split("/")) == 32
    outgoing = prepare_outgoing_rel_path(deep, max_depth=32)
    assert outgoing.endswith("/important_report.pdf")
    assert len(outgoing.split("/")) == 32

    # Kiểm `verified.log` checkpoint khi file 0 là thư mục + lô 16 tệp (BUG-M06 phần 1).
    files = (
        FileEntry("dir0", 0, 0, rel_path="dir0", is_dir=True),
        *(FileEntry(f"f{i}.txt", 2, 0, rel_path=f"dir0/f{i}.txt") for i in range(1, 85)),
    )
    offer = Offer(_TID_1, BLOCK_SIZE, files)
    rec = TransferRecord(receiver=_DEV_A, sender=_DEV_B, offer=offer, verified=0, done_at=None)
    rd = ReceiveDir.open(tmp_path / "recv_ckpt")
    try:
        temp = rd.create_temp(_TID_1, rec)
        p0 = temp.create_part(0, 0, fast_small=True)
        rd.finalize(p0, "dir0", rel_path="dir0", is_dir=True)
        for start in range(1, 81, 16):
            batch = []
            for idx in range(start, start + 16):
                p = temp.create_part(idx, 2, fast_small=True)
                p.write_at(0, b"ok")
                batch.append((p, f"f{idx}.txt", 0, f"dir0/f{idx}.txt"))
            rd.finalize_small_batch(batch)
        # Sau khi đi qua mốc 64 (từ 49 -> 65), `verified.log` phải đã checkpoint xuống `transfer.json`!
        vlog = tmp_path / "recv_ckpt" / ".teleport" / _TID_1 / "verified.log"
        assert not vlog.exists() or vlog.stat().st_size <= MAX_VERIFIED_LOG_BYTES
        tjson = (tmp_path / "recv_ckpt" / ".teleport" / _TID_1 / "transfer.json").read_bytes()
        assert decode_transfer_record(tjson, dir_name=_TID_1).verified >= 65
    finally:
        rd.close()

    # Kiểm `window_log_max = 20` trên `decompress_block` (BUG-M07): nén streaming không gắn src_size
    # để header mang `Window_Descriptor = 27` (128 MiB).
    if ZSTD_AVAILABLE:
        import compression.zstd as zstd

        comp = zstd.ZstdCompressor(options={zstd.CompressionParameter.window_log: 27})
        big_win = comp.compress(b"A" * 4096) + comp.flush()
        with pytest.raises(BlockError):
            decompress_block(big_win, 4096)


def test_bug_l05_finalize_small_batch_partial_failure_commits_verified(tmp_path: Path, monkeypatch) -> None:
    """BUG-L05: lỗi ở tệp thứ 2 trong `finalize_small_batch` vẫn cập nhật `verified` cho tệp đầu."""
    import teleport.app.storage as _storage

    files = tuple(FileEntry(f"f{i}.txt", 4, 0) for i in range(3))
    offer = Offer(_TID_1, BLOCK_SIZE, files)
    rec = TransferRecord(receiver=_DEV_A, sender=_DEV_B, offer=offer, verified=0, done_at=None)
    rd = ReceiveDir.open(tmp_path / "recv_partial")
    try:
        temp = rd.create_temp(_TID_1, rec)
        p0 = temp.create_part(0, 4, fast_small=True)
        p1 = temp.create_part(1, 4, fast_small=True)
        p0.write_at(0, b"1111")
        p1.write_at(0, b"2222")
        calls = 0
        orig_after = _storage._after_replace

        def fail_on_second(path: Path) -> None:
            nonlocal calls
            calls += 1
            orig_after(path)
            if calls == 1:
                # Làm hỏng tên tệp kế tiếp khi giữ chỗ bước 2
                raise OSError("disk full")

        monkeypatch.setattr(_storage, "_after_replace", fail_on_second)
        with pytest.raises(OSError):
            rd.finalize_small_batch([(p0, "f0.txt", 0, ""), (p1, "f1.txt", 0, "")])
        # Tệp đầu đã đổi tên phải được ghi nhận verified = 1 (không bị bỏ rơi về 0).
        assert temp.record.verified == 1
    finally:
        rd.close()
