"""Logic sans-IO cho `stream-v1` (kết nối dữ liệu bền vững + pipeline đa file) và `multi-stream-v1`.

Tách riêng khỏi nhánh 1-1 tuần tự cũ để giữ nguyên 100% tương thích ngược khi làm việc với máy
bản cũ chưa khai báo `CAP_STREAM_V1`. Mọi thao tác I/O mạng và đĩa đều phát ra `TransferAction`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, MAX_BLOCKS, block_count
from teleport.core.messages import (
    CAP_MULTI_STREAM_V1,
    CAP_STREAM_V1,
    MAX_DATA_STREAMS,
    MAX_OFFER_FILES,
    CancelReason,
    Complete,
    DataStreamOpen,
    Resume,
    Verified,
    validate_device_id,
    validate_transfer_id,
)
from teleport.core.transfer_types import (
    DEFAULT_LARGE_STREAMS,
    MULTI_STREAM_LARGE_BYTES,
    MULTI_STREAM_MIN_BYTES,
    PIPE_MAX_BYTES,
    PIPE_MAX_FILES,
    SMALL_FINALIZE_BATCH,
    CheckSource,
    ClearBlocks,
    CloseDataStreams,
    DataUnreachable,
    Direction,
    FailureDetail,
    FileVerified,
    Finalize,
    OpenDataStream,
    OpenPart,
    Outcome,
    PrepareDelta,
    Reread,
    StreamRecvReady,
    StreamSendFile,
    SyncPart,
    TransferAction,
    WriteBlock,
    _block_len,
    _check_bad,
    _check_digest,
    _check_id,
    _check_range,
    _copy_bitfield,
    _DoneMemo,
    _manifest_digest,
    _Peer,
    _PipeFile,
    _Recv,
    _retry_delay,
    _Send,
    _SendFile,
)

if TYPE_CHECKING:
    from teleport.core.transfer import TransferEngine


def peer_supports_stream(engine: TransferEngine, peer: _Peer) -> bool:
    return engine._stream_enabled and CAP_STREAM_V1 in peer.caps


def peer_supports_multi_stream(engine: TransferEngine, peer: _Peer) -> bool:
    return (
        engine._multi_stream_enabled
        and peer_supports_stream(engine, peer)
        and CAP_MULTI_STREAM_V1 in peer.caps
    )


def choose_stream_count(remaining_bytes: int, multi_enabled: bool, max_streams: int) -> int:
    """Chọn số luồng TCP song song `K` cho một file theo dung lượng còn thiếu."""
    if not multi_enabled or remaining_bytes < MULTI_STREAM_MIN_BYTES:
        return 1
    cap = max(1, min(max_streams, MAX_DATA_STREAMS))
    if remaining_bytes >= MULTI_STREAM_LARGE_BYTES:
        return min(cap, DEFAULT_LARGE_STREAMS)
    return min(cap, 2)


def _pipe_push_batch(engine: TransferEngine, peer: _Peer, t: _Recv, pf: _PipeFile) -> None:
    if not pf.unbatched:
        return
    token = engine._next_token
    engine._next_token += 1
    batch = pf.unbatched
    pf.unbatched = []
    pf.batches[token] = batch
    engine._emit(SyncPart(peer.device_id, t.key.transfer_id, pf.file_index, token, tuple(batch)))


def _all_pipe_batches_empty(t: _Recv) -> bool:
    return all(not pf.batches for pf in t.pipe.values())


def stream_init_recv(engine: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Bắt đầu lượt nhận ở chế độ `stream-v1`: mở file đầu tiên được chọn trước `temp_created`."""
    t.stream_mode = True
    t.stream_seq = 0
    t.stream_retry_msg = None
    t.pipe.clear()
    t.early_roots.clear()
    first_idx = t.first_selected_index()
    t.pipe_next = first_idx
    t.next_finalize = first_idx
    t.file_index = first_idx
    _open_pipe_file(engine, peer, t, first_idx, now, send_resume=False)


def stream_adopt_restored_recv(engine: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Chuyển lượt nhận vừa khôi phục từ đĩa sang `stream-v1` khi `control_up` hỗ trợ."""
    if t.stream_mode:
        return
    t.stream_mode = True
    t.stream_seq = 0
    t.stream_retry_msg = None
    t.pipe.clear()
    t.early_roots.clear()
    idx = t.file_index
    t.next_finalize = idx
    t.pipe_next = idx + 1
    pf = _PipeFile(
        file_index=idx,
        size=t.size_f,
        n=t.n_f,
        bits=t.bits,
        leaves=t.leaves,
        have_count=t.have_count,
        have_bytes=t.have_bytes,
        pending=set(t.pending),
        pending_bytes=t.pending_bytes,
        unbatched=list(t.unbatched),
        batches=dict(t.batches),
        hw=t.hw,
        root=t.root,
        bad_count=t.bad_count,
        verify_failures=t.verify_failures,
        rereading=t.rereading,
        finalizing=t.finalizing,
        delta_pending=t.delta_pending,
    )
    t.pipe[idx] = pf
    t.unbatched = []
    t.batches = {}
    t.pending = set()
    t.pending_bytes = 0
    if pf.unbatched:
        _pipe_push_batch(engine, peer, t, pf)


def _open_pipe_file(
    engine: TransferEngine, peer: _Peer, t: _Recv, index: int, now: float, *, send_resume: bool
) -> _PipeFile:
    import teleport.core.transfer as _transfer

    entry = t.offer.files[index]
    size = entry.size
    n = block_count(size)
    pf = _PipeFile(
        file_index=index,
        size=size,
        n=n,
        bits=Bitfield(n),
        leaves=bytearray(DIGEST_SIZE * n),
        root=t.early_roots.pop(index, None),
    )
    t.pipe[index] = pf
    t.pipe_next = max(t.pipe_next, index + 1)
    engine._emit(OpenPart(peer.device_id, t.key.transfer_id, index, size))
    if engine._delta_enabled and t.offer.delta and size >= _transfer.DELTA_MIN_FILE_SIZE and not entry.is_dir:
        pf.delta_pending = True
        engine._emit(PrepareDelta(peer.device_id, t.key.transfer_id, index, entry))
    elif send_resume and t.created and not t.paused and peer.control is not None:
        stream_send_file_resume(engine, peer, t, pf, now)
    return pf


def stream_send_file_resume(engine: TransferEngine, peer: _Peer, t: _Recv, pf: _PipeFile, now: float) -> None:
    """Gửi `Resume` (kèm `streams=K`) cho một file trong cửa sổ pipeline và mở `DataStreamOpen` nếu chưa."""
    assert peer.control is not None
    if pf.delta_pending or pf.finalizing or pf.rereading or pf.reread_ok:
        return
    seq = peer.next_seq
    peer.next_seq += 1
    full = pf.have_count == pf.n
    remaining = max(0, pf.size - pf.have_bytes)
    streams = (
        1
        if full
        else choose_stream_count(
            remaining, peer_supports_multi_stream(engine, peer), engine._max_data_streams
        )
    )
    pf.streams = streams
    pf.resume_sent = True
    tid = t.key.transfer_id
    engine._send(peer, Resume(tid, pf.file_index, seq, pf.bits.to_base64(), streams=streams))
    t.sent_resume = True
    if full:
        return
    engine._emit(
        StreamRecvReady(peer.device_id, tid, pf.file_index, pf.size, _copy_bitfield(pf.bits), streams)
    )
    if t.stream_seq == 0:
        t.stream_seq = seq
        control_id, client = peer.control
        if client:
            engine._emit(OpenDataStream(peer.device_id, control_id, DataStreamOpen(tid, 0, seq)))


def stream_fill_pipeline(engine: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Trượt cửa sổ pipeline tối đa `PIPE_MAX_FILES` file và `PIPE_MAX_BYTES` byte chưa xác minh."""
    if not t.stream_mode or not t.created or t.paused or peer.control is None:
        return
    # Trước tiên gửi `Resume` cho các file đã mở ở `t.pipe` nhưng chưa gửi (vd: file 0 mở trước temp_created).
    for idx in sorted(t.pipe):
        pf = t.pipe[idx]
        if not pf.resume_sent and not pf.delta_pending and not pf.batches:
            stream_send_file_resume(engine, peer, t, pf, now)

    total_files = len(t.offer.files)
    active_bytes = sum(pf.size for pf in t.pipe.values())
    while t.pipe_next < total_files and len(t.pipe) < PIPE_MAX_FILES:
        if not t.is_selected(t.pipe_next):
            t.pipe_next += 1
            continue
        entry = t.offer.files[t.pipe_next]
        if t.pipe and active_bytes + entry.size > PIPE_MAX_BYTES:
            break
        pf = _open_pipe_file(engine, peer, t, t.pipe_next, now, send_resume=True)
        active_bytes += entry.size


def stream_resync_recv(engine: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Đồng bộ lại sau khi nối lại kênh điều khiển / gỡ tạm dừng / phục hồi luồng bị đứt."""
    if not t.stream_mode:
        return
    stream_try_finalize(engine, peer, t, flush=True)
    engine._emit(CloseDataStreams(peer.device_id, t.key.transfer_id))
    t.stream_seq = 0
    t.stream_retry_msg = None
    t.resume_at = None
    for idx in sorted(t.pipe):
        pf = t.pipe[idx]
        pf.resume_sent = False
        if pf.unbatched:
            _pipe_push_batch(engine, peer, t, pf)
    t.want_resume = True
    if peer.control is not None and t.created and not t.paused and _all_pipe_batches_empty(t):
        t.want_resume = False
        stream_fill_pipeline(engine, peer, t, now)


def stream_recover_recv(
    engine: TransferEngine, device_id: str, transfer_id: str, now: float
) -> list[TransferAction]:
    """App báo luồng nhận đứt toàn bộ hoặc treo lỗ hổng quá hạn: xin `Resume` sạch cho các file dở."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    now = engine._check_now(now)
    engine._accept_now(now)
    found = engine._running_recv(device_id, transfer_id)
    if found is None or not found[1].stream_mode:
        return []
    peer, t = found
    if t.paused or peer.control is None:
        return []
    stream_resync_recv(engine, peer, t, now)
    return engine._finish()


def stream_send_disconnected(
    engine: TransferEngine, device_id: str, transfer_id: str, now: float
) -> list[TransferAction]:
    """App báo toàn bộ kết nối gửi đã đứt ở phía client điều khiển: đặt lại `stream_seq` để mở lại."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    now = engine._check_now(now)
    engine._accept_now(now)
    peer = engine._peers.get(device_id)
    if peer is None or peer.control is None or not peer.control[1]:
        return []
    t = peer.transfers.get((Direction.SEND, transfer_id))
    if not isinstance(t, _Send) or not t.stream_mode or t.stream_seq == 0:
        return []
    old_seq = t.stream_seq
    engine._emit(CloseDataStreams(peer.device_id, transfer_id, before_seq=old_seq + 1))
    t.stream_seq = 0
    t.stream_retry_msg = None
    t.retry_at = None
    t.stream_files_sent.clear()
    return engine._finish()


def stream_block_received(
    engine: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    index: int,
    digest: bytes,
    now: float,
) -> list[TransferAction]:
    """Bên nhận nhận khối `(file_index, index)` đúng thứ tự (sau bộ đệm sắp thứ tự), khớp hash."""
    import teleport.core.transfer as _transfer

    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_range("index", index, MAX_BLOCKS - 1)
    _check_digest("digest", digest)
    now = engine._check_now(now)
    engine._accept_now(now)
    found = engine._running_recv(device_id, transfer_id)
    if found is None or not found[1].stream_mode:
        return []
    peer, t = found
    pf = t.pipe.get(file_index)
    if pf is None or pf.finalizing or pf.rereading or pf.reread_ok:
        return []
    if index >= pf.n:
        _stream_bad_block(engine, peer, t, pf, now)
        return engine._finish()
    if index in pf.bits or index in pf.pending:
        return []
    if index > pf.hw + 1:
        _stream_bad_block(engine, peer, t, pf, now)
        return engine._finish()
    pf.bad_count = 0
    start = index * DIGEST_SIZE
    pf.leaves[start : start + DIGEST_SIZE] = digest
    engine._emit(WriteBlock(device_id, transfer_id, file_index, index))
    pf.pending.add(index)
    pf.pending_bytes += _block_len(pf.size, index)
    pf.unbatched.append((index, digest))
    pf.hw = max(pf.hw, index)
    if len(pf.unbatched) >= _transfer.SYNC_EVERY or pf.have_count + len(pf.pending) == pf.n:
        _pipe_push_batch(engine, peer, t, pf)
    if pf.have_count + len(pf.pending) == pf.n:
        stream_fill_pipeline(engine, peer, t, now)
    return engine._finish()


def stream_block_bad(
    engine: TransferEngine, device_id: str, transfer_id: str, file_index: int | None, now: float
) -> list[TransferAction]:
    """Bên nhận gặp khối sai header hoặc sai hash trên luồng `DataStreamOpen`."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    now = engine._check_now(now)
    engine._accept_now(now)
    found = engine._running_recv(device_id, transfer_id)
    if found is None or not found[1].stream_mode:
        return []
    peer, t = found
    pf = t.pipe.get(file_index) if file_index is not None else t.pipe.get(t.next_finalize)
    if pf is None and t.pipe:
        pf = next(iter(t.pipe.values()))
    if pf is not None:
        _stream_bad_block(engine, peer, t, pf, now)
    return engine._finish()


def _stream_bad_block(engine: TransferEngine, peer: _Peer, t: _Recv, pf: _PipeFile, now: float) -> None:
    import teleport.core.transfer as _transfer

    pf.bad_count += 1
    if pf.bad_count > _transfer.MAX_BAD_BLOCKS:
        engine._fail(t, CancelReason.ERROR, FailureDetail.CORRUPT_BLOCKS, now, file_index=pf.file_index)
    else:
        stream_resync_recv(engine, peer, t, now)


def stream_delta_done(
    engine: TransferEngine,
    peer: _Peer,
    t: _Recv,
    file_index: int,
    pairs: Sequence[tuple[int, bytes]],
    part_blocks: int,
    now: float,
) -> None:
    pf = t.pipe.get(file_index)
    if pf is None or not pf.delta_pending:
        return
    if part_blocks > pf.n:
        raise ValueError(f"part_blocks ({part_blocks}) vượt số khối của file ({pf.n})")
    pf.delta_pending = False
    pf.hw = max(pf.hw, part_blocks - 1)
    for idx, digest in pairs:
        if idx not in pf.bits:
            pf.bits.set(idx)
            start = idx * DIGEST_SIZE
            pf.leaves[start : start + DIGEST_SIZE] = digest
            blen = _block_len(pf.size, idx)
            pf.have_count += 1
            pf.have_bytes += blen
            t.delta_reused_bytes += blen
    if t.created and not t.paused and peer.control is not None:
        stream_send_file_resume(engine, peer, t, pf, now)


def stream_synced(
    engine: TransferEngine, peer: _Peer, t: _Recv, file_index: int, token: int, now: float
) -> None:
    pf = t.pipe.get(file_index)
    if pf is None or token not in pf.batches:
        return
    for index, _digest in pf.batches.pop(token):
        length = _block_len(pf.size, index)
        pf.bits.set(index)
        pf.have_count += 1
        pf.have_bytes += length
        pf.pending.discard(index)
        pf.pending_bytes -= length
    if (
        t.want_resume
        and not t.paused
        and peer.control is not None
        and t.created
        and _all_pipe_batches_empty(t)
    ):
        t.want_resume = False
        stream_fill_pipeline(engine, peer, t, now)
    if pf.have_count == pf.n:
        _stream_maybe_reread(engine, peer, t, pf)


def _stream_maybe_reread(engine: TransferEngine, peer: _Peer, t: _Recv, pf: _PipeFile) -> None:
    if (
        pf.have_count == pf.n
        and pf.root is not None
        and not pf.rereading
        and not pf.reread_ok
        and not pf.finalizing
    ):
        pf.rereading = True
        engine._emit(Reread(peer.device_id, t.key.transfer_id, pf.file_index, pf.leaves))


def stream_on_complete(engine: TransferEngine, peer: _Peer, t: _Recv, msg: Complete, now: float) -> None:
    index = msg.file_index
    tid = msg.transfer_id
    if index < t.next_finalize:
        engine._send(peer, Verified(tid, index))
        return
    if index >= len(t.offer.files):
        engine._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=None)
        return
    pf = t.pipe.get(index)
    if pf is None:
        # Bên gửi đồng bộ lại `Complete` của file pipeline cũ mà bên nhận chưa mở lại sau khởi động lại.
        root = bytes.fromhex(msg.merkle_root)
        prev = t.early_roots.get(index)
        if prev is not None and prev != root:
            engine._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=index)
            return
        t.early_roots[index] = root
        return
    root = bytes.fromhex(msg.merkle_root)
    if pf.root is not None and pf.root != root:
        engine._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=index)
        return
    pf.root = root
    _stream_maybe_reread(engine, peer, t, pf)


def stream_reread_done(
    engine: TransferEngine,
    peer: _Peer,
    t: _Recv,
    file_index: int,
    bad: Sequence[int],
    root: bytes | None,
    now: float,
) -> None:
    import teleport.core.transfer as _transfer

    pf = t.pipe.get(file_index)
    if pf is None or not pf.rereading:
        return
    bad_blocks = _check_bad(bad)
    if bad_blocks and bad_blocks[-1] >= pf.n:
        raise ValueError(f"bad có chỉ số ngoài số khối của file {file_index}")
    pf.rereading = False
    tid = t.key.transfer_id
    if bad_blocks:
        cleared: list[int] = []
        for idx in bad_blocks:
            if idx in pf.bits:
                pf.bits.clear(idx)
                pf.have_count -= 1
                pf.have_bytes -= _block_len(pf.size, idx)
                cleared.append(idx)
        if cleared:
            engine._emit(ClearBlocks(peer.device_id, tid, file_index, tuple(cleared)))
    elif root != pf.root:
        pf.bits = Bitfield(pf.n)
        pf.have_count = 0
        pf.have_bytes = 0
        engine._emit(ClearBlocks(peer.device_id, tid, file_index, None))
    else:
        pf.reread_ok = True
        stream_try_finalize(engine, peer, t)
        return
    pf.verify_failures += 1
    if pf.verify_failures > _transfer.MAX_VERIFY_FAILURES:
        engine._fail(t, CancelReason.ERROR, FailureDetail.VERIFY_FAILED, now, file_index=file_index)
    else:
        stream_resync_recv(engine, peer, t, now)


def stream_try_finalize(engine: TransferEngine, peer: _Peer, t: _Recv, *, flush: bool = False) -> None:
    """Phát `Finalize` đúng thứ tự tăng dần `t.next_finalize` để `transfer.json.verified` luôn đơn điệu.

    Với chuỗi tệp nhỏ `fast_small` (`0 < size <= BLOCK_SIZE`, không phải thư mục) liền kề nhau:
    khi các tệp nhỏ kế tiếp trong `t.pipe` đã bắt đầu nhận dữ liệu từ peer, đợi chúng hoàn tất
    `Reread` để phát đồng loạt tối đa `SMALL_FINALIZE_BATCH` lệnh `Finalize` (tránh chia vụn lô
    thành 2–3 tệp). Nếu tệp kế tiếp chưa có dữ liệu nào (peer cũ chờ `Verified` từng tệp) hoặc
    `flush=True`, xả ngay các tệp đã `reread_ok` để không bao giờ deadlock.
    """
    first = t.pipe.get(t.next_finalize)
    if first is None or not first.reread_ok:
        return
    first_entry = t.offer.files[first.file_index]
    is_small = not first_entry.is_dir and 0 < first_entry.size <= BLOCK_SIZE
    if not is_small:
        if first.finalizing:
            return
        first.finalizing = True
        engine._emit(
            Finalize(
                peer.device_id,
                t.key.transfer_id,
                first.file_index,
                t.names[first.file_index],
                first_entry.mtime,
                rel_path=first_entry.rel_path,
                is_dir=first_entry.is_dir,
            )
        )
        return

    # Đếm chuỗi tệp nhỏ liền kề (trong danh sách được chọn) đã `reread_ok` từ `t.next_finalize` trở đi.
    ready: list[_PipeFile] = []
    idx: int | None = t.next_finalize
    while idx is not None and len(ready) < SMALL_FINALIZE_BATCH:
        pf = t.pipe.get(idx)
        if pf is None:
            break
        entry = t.offer.files[pf.file_index]
        if entry.is_dir or not (0 < entry.size <= BLOCK_SIZE):
            break
        if pf.reread_ok:
            ready.append(pf)
            idx = t.next_selected_index(idx)
            continue
        # Tệp nhỏ liền sau chưa `reread_ok`: chỉ đợi gom đủ lô nếu peer thực sự đã đẩy dữ liệu cho nó.
        if (
            not flush
            and not t.paused
            and not any(p.finalizing for p in ready)
            and (pf.have_count > 0 or bool(pf.pending) or pf.root is not None or pf.rereading)
        ):
            return
        break

    for pf in ready:
        if not pf.finalizing:
            entry = t.offer.files[pf.file_index]
            pf.finalizing = True
            engine._emit(
                Finalize(
                    peer.device_id,
                    t.key.transfer_id,
                    pf.file_index,
                    t.names[pf.file_index],
                    entry.mtime,
                    rel_path=entry.rel_path,
                    is_dir=entry.is_dir,
                )
            )


def stream_finalized(
    engine: TransferEngine, peer: _Peer, t: _Recv, file_index: int, name: str, now: float
) -> None:
    pf = t.pipe.get(file_index)
    if pf is None or file_index != t.next_finalize or not pf.finalizing:
        return
    tid = t.key.transfer_id
    del t.pipe[file_index]
    if peer.control is not None:
        engine._send(peer, Verified(tid, file_index))
    engine._report(FileVerified(t.key, file_index, name))
    t.verified_bytes += pf.size
    next_fin = t.next_selected_index(file_index)
    n_total = len(t.offer.files)
    if next_fin is not None:
        t.next_finalize = next_fin
        t.file_index = next_fin
        stream_try_finalize(engine, peer, t)
        stream_fill_pipeline(engine, peer, t, now)
        return
    t.next_finalize = n_total
    t.file_index = n_total
    t.have_count = t.have_bytes = 0
    engine._end(t, Outcome.DONE)
    engine._remember(
        peer,
        Direction.RECEIVE,
        tid,
        _DoneMemo(n_total, _manifest_digest(t.offer), now, engine._order()),
    )


def stream_suspend_flush(engine: TransferEngine, peer: _Peer, t: _Recv) -> None:
    """Đẩy nốt mọi `unbatched` trong cửa sổ pipeline trước `SuspendTemp`."""
    for idx in sorted(t.pipe):
        _pipe_push_batch(engine, peer, t, t.pipe[idx])


def stream_recv_bytes(t: _Recv) -> tuple[int, int]:
    """Trả `(have_bytes, pending_bytes)` tổng hợp trên tất cả file đang mở trong `t.pipe`."""
    have = sum(pf.have_bytes for pf in t.pipe.values())
    pending = sum(pf.pending_bytes for pf in t.pipe.values())
    return have, pending


def stream_is_verifying(t: _Recv) -> bool:
    return (
        bool(t.pipe)
        and any(pf.rereading or pf.finalizing for pf in t.pipe.values())
        and all(pf.have_count == pf.n for pf in t.pipe.values())
    )


def stream_on_resume(
    engine: TransferEngine,
    peer: _Peer,
    t: _Send,
    state: _SendFile,
    index: int,
    seq: int,
    have: Bitfield,
    full: bool,
    streams: int,
) -> None:
    """Bên gửi xử lý `Resume` ở chế độ `stream-v1`: không đóng luồng bền vững, đẩy vào hàng gửi."""
    tid = t.key.transfer_id
    t.stream_mode = True
    if full:
        if state.root is not None:
            engine._send(peer, Complete(tid, index, state.root.hex()))
        elif state.sent_count == state.n and not state.checking:
            state.checking = True
            unhashed = _copy_bitfield(state.unhashed) if state.unhashed is not None else None
            engine._emit(CheckSource(peer.device_id, tid, index, state.leaves, unhashed=unhashed))
        return
    assert peer.control is not None
    control_id, client = peer.control
    if index in t.stream_files_sent:
        # Bên nhận xin `Resume` lại cùng file (phục hồi sau đứt luồng/khối sai): chỉ đóng phiên cũ hơn `seq`.
        engine._emit(CloseDataStreams(peer.device_id, tid, before_seq=seq))
        t.stream_seq = 0
        t.stream_retry_msg = None
        t.retry_at = None
        t.stream_files_sent.clear()
    t.stream_files_sent.add(index)
    if t.stream_seq == 0:
        t.stream_seq = seq
        if client:
            engine._emit(OpenDataStream(peer.device_id, control_id, DataStreamOpen(tid, 0, seq)))
    eff_streams = (
        min(streams, engine._max_data_streams, MAX_DATA_STREAMS)
        if peer_supports_multi_stream(engine, peer)
        else 1
    )
    size = t.offer.files[index].size
    engine._emit(StreamSendFile(peer.device_id, tid, index, seq, size, _copy_bitfield(have), eff_streams))


def outgoing_stream_opened(
    engine: TransferEngine,
    device_id: str,
    control_id: int,
    msg: DataStreamOpen,
    now: float,
) -> list[TransferAction]:
    """Client mở thành công kết nối luồng chính `DataStreamOpen`: đặt lại bộ đếm lỗi mở."""
    validate_device_id(device_id)
    _check_id("control_id", control_id)
    now = engine._check_now(now)
    engine._accept_now(now)
    peer = engine._current_peer(device_id, control_id)
    if peer is None or not peer.control or not peer.control[1]:
        return []
    peer.open_failures = 0
    peer.unreachable_reported = False
    for d in (Direction.SEND, Direction.RECEIVE):
        t = peer.transfers.get((d, msg.transfer_id))
        if t is not None and t.stream_mode:
            t.stream_retry_msg = None
            if isinstance(t, _Send):
                t.retry_at = None
            else:
                t.resume_at = None
    return engine._finish()


def outgoing_stream_failed(
    engine: TransferEngine,
    device_id: str,
    control_id: int,
    msg: DataStreamOpen,
    now: float,
) -> list[TransferAction]:
    """Client mở luồng chính `DataStreamOpen` thất bại: tăng lỗi, báo `DataUnreachable`, hẹn thử lại."""
    import teleport.core.transfer as _transfer

    validate_device_id(device_id)
    _check_id("control_id", control_id)
    now = engine._check_now(now)
    engine._accept_now(now)
    peer = engine._current_peer(device_id, control_id)
    if peer is None or not peer.control or not peer.control[1]:
        return []
    target: _Send | _Recv | None = None
    for d in (Direction.SEND, Direction.RECEIVE):
        cand = peer.transfers.get((d, msg.transfer_id))
        if cand is not None and cand.stream_mode and cand.stream_seq == msg.seq and not cand.paused:
            target = cand
            break
    if target is None:
        return []
    peer.open_failures += 1
    if peer.open_failures == _transfer.DATA_FAIL_REPORT_AFTER and not peer.unreachable_reported:
        peer.unreachable_reported = True
        engine._report(DataUnreachable(device_id))
    delay = _retry_delay(peer.open_failures)
    target.stream_retry_msg = msg
    if isinstance(target, _Send):
        target.retry_at = now + delay
    else:
        target.resume_at = now + delay
    return engine._finish()


def stream_block_read(
    engine: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    index: int,
    digest: bytes,
    now: float,
) -> list[TransferAction]:
    """Bên gửi đã đọc và băm khối `(file_index, index)` cho luồng `stream-v1`."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_range("index", index, MAX_BLOCKS - 1)
    _check_digest("digest", digest)
    now = engine._check_now(now)
    engine._accept_now(now)
    peer = engine._peers.get(device_id)
    if peer is None:
        return []
    t = peer.transfers.get((Direction.SEND, transfer_id))
    if not isinstance(t, _Send) or not t.stream_mode:
        return []
    if file_index >= len(t.offer.files):
        return []
    size = t.offer.files[file_index].size
    if index >= block_count(size):
        raise ValueError(f"index {index} ngoài số khối của file {file_index}")
    state = t.states.get(file_index)
    if state is None:
        return []
    start = index * DIGEST_SIZE
    if index in state.sent:
        if state.unhashed is not None and index in state.unhashed:
            state.leaves[start : start + DIGEST_SIZE] = digest
            state.unhashed.clear(index)
            return engine._finish()
        if state.leaves[start : start + DIGEST_SIZE] != digest:
            engine._fail(t, CancelReason.SOURCE_CHANGED, None, now, file_index=file_index)
        return engine._finish()
    state.leaves[start : start + DIGEST_SIZE] = digest
    state.sent.set(index)
    state.sent_count += 1
    state.sent_bytes += _block_len(size, index)
    if state.sent_count == state.n and state.root is None and not state.checking:
        state.checking = True
        unhashed = _copy_bitfield(state.unhashed) if state.unhashed is not None else None
        engine._emit(CheckSource(device_id, transfer_id, file_index, state.leaves, unhashed=unhashed))
    return engine._finish()


def stream_on_delta_match(
    engine: TransferEngine, peer: _Peer, t: _Recv, file_index: int, seq: int, matched: tuple[int, ...]
) -> bool:
    pf = t.pipe.get(file_index)
    if pf is None or not pf.delta_pending:
        return False
    from teleport.core.transfer_types import DeltaMatched

    engine._emit(DeltaMatched(peer.device_id, t.key.transfer_id, file_index, seq, matched))
    return True
