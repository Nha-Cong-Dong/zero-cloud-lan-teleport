"""Luồng nghiệp vụ bên gửi trên `TransferEngine`."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from teleport.core import transfer_stream as _stream
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, MAX_BLOCKS, MAX_FILE_SIZE, block_count
from teleport.core.messages import (
    MAX_OFFER_FILES,
    MAX_SAFE_INTEGER,
    Accept,
    Cancel,
    CancelReason,
    Complete,
    DataOpen,
    DeltaMatch,
    DeltaProbe,
    FileEntry,
    MessageError,
    Offer,
    Reject,
    Resume,
    SwarmOffer,
    Verified,
    validate_device_id,
    validate_transfer_id,
)
from teleport.core.transfer_types import (
    CheckSource,
    Direction,
    FailureDetail,
    FileVerified,
    OpenData,
    Outcome,
    TransferAction,
    TransferIdInUse,
    TransferKey,
    _block_len,
    _check_bool,
    _check_digest,
    _check_id,
    _check_range,
    _copy_bitfield,
    _DataConn,
    _Latest,
    _Peer,
    _Send,
    _SendFile,
    _Tombstone,
)

if TYPE_CHECKING:
    from teleport.core.transfer import TransferEngine


def send(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    files: Sequence[FileEntry],
    now: float,
    *,
    delta: bool | None = None,
    swarm: SwarmOffer | None = None,
) -> list[TransferAction]:
    """Tạo lượt gửi `files` tới `device_id` với mã `transfer_id` (do bên gọi sinh, UUID4).

    Gửi tới chính máy này → ValueError; `files` sai → MessageError; `transfer_id` đã có
    trong bảng của thiết bị đó, ở bất kỳ chiều nào → TransferIdInUse.
    """
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    if isinstance(files, str | bytes) or not isinstance(files, Sequence):
        raise MessageError("files phải là một dãy FileEntry")
    use_delta = self._delta_enabled if delta is None else _check_bool("delta", delta)
    offer = Offer(transfer_id, BLOCK_SIZE, tuple(files), delta=use_delta, swarm=swarm)
    now = self._check_now(now)
    if device_id == self._own_id:
        raise ValueError("không gửi file cho chính máy này")
    peer = self._peers.get(device_id)
    if peer is not None and (
        (Direction.SEND, transfer_id) in peer.transfers
        or (Direction.RECEIVE, transfer_id) in peer.transfers
        or peer.memory.knows(transfer_id, now)
        or TransferKey(device_id, Direction.RECEIVE, transfer_id) in self._suspended
        or TransferKey(device_id, Direction.SEND, transfer_id) in self._suspended
    ):
        raise TransferIdInUse(f"transfer_id {transfer_id} đã được dùng với thiết bị này")
    self._accept_now(now)
    if peer is None:
        peer = self._peers[device_id] = _Peer(device_id)
    t = _Send(
        key=TransferKey(device_id, Direction.SEND, transfer_id),
        offer=offer,
        names=tuple(entry.rel_path if entry.rel_path else entry.name for entry in offer.files),
        total_size=sum(entry.size for entry in offer.files),
        verified=bytearray(len(offer.files)),
    )
    self._add_transfer(peer, t)
    if peer.control is not None:
        self._send(peer, offer)
    elif peer.offline_since is None:
        peer.offline_since = now
    return self._finish()


def send_delta_probe(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    seq: int,
    hashes: Sequence[tuple[int, str]],
    now: float,
) -> list[TransferAction]:
    """Bên nhận gửi một lô `delta_probe` trong lúc chuẩn bị delta."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_id("seq", seq)
    msg = DeltaProbe(transfer_id, file_index, seq, tuple(hashes))
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is None:
        return []
    peer, t = found
    if t.stream_mode:
        pf = t.pipe.get(file_index)
        if pf is None or not pf.delta_pending:
            return []
        max_blocks = pf.n
    else:
        if not t.delta_pending or t.file_index != file_index:
            return []
        max_blocks = t.n_f
    for idx, _ in msg.hashes:
        if idx >= max_blocks:
            raise ValueError(f"chỉ số khối {idx} ngoài phạm vi file {file_index}")
    if t.created and peer.control is not None:
        self._send(peer, msg)
    return self._finish()


def delta_checked(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    seq: int,
    matched: Sequence[tuple[int, bytes]],
    now: float,
) -> list[TransferAction]:
    """Bên gửi hoàn tất kiểm tra `CheckDelta`: ghi nhận khối khớp và gửi `delta_match`."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_id("seq", seq)
    if isinstance(matched, str | bytes) or not isinstance(matched, Sequence):
        raise TypeError("matched phải là dãy cặp (index, digest)")
    pairs: list[tuple[int, bytes]] = []
    previous = -1
    for item in matched:
        if not isinstance(item, list | tuple) or len(item) != 2:
            raise ValueError("mỗi phần tử của matched phải là cặp (index, digest)")
        idx, digest = item
        _check_range("index", idx, MAX_BLOCKS - 1)
        if idx <= previous:
            raise ValueError("chỉ số khối trong matched phải tăng ngặt")
        previous = idx
        pairs.append((idx, _check_digest("digest", digest)))
    now = self._check_now(now)
    self._accept_now(now)
    found = self._lookup(device_id, Direction.SEND, transfer_id)
    if found is None:
        return []
    peer, t = found
    assert isinstance(t, _Send)
    if file_index >= len(t.offer.files) or t.verified[file_index]:
        return []
    size = t.offer.files[file_index].size
    n = block_count(size)
    for idx, _ in pairs:
        if idx >= n:
            raise ValueError(f"chỉ số khối {idx} ngoài phạm vi file {file_index}")
    if t.restored:
        for j in range(file_index):
            if not t.verified[j]:
                self._mark_verified(t, j)
    state = t.states.get(file_index)
    if state is None:
        state = _SendFile(n, Bitfield(n), bytearray(DIGEST_SIZE * n), seeded=True)
        t.states[file_index] = state
        t.served = True
    elif t.restored and not state.seeded:
        if len(state.leaves) != DIGEST_SIZE * n:
            state.leaves = bytearray(DIGEST_SIZE * n)
        state.seeded = True
    for idx, digest in pairs:
        start = idx * DIGEST_SIZE
        if idx in state.sent:
            if state.unhashed is not None and idx in state.unhashed:
                state.leaves[start : start + DIGEST_SIZE] = digest
                state.unhashed.clear(idx)
            elif state.leaves[start : start + DIGEST_SIZE] != digest:
                self._fail(t, CancelReason.SOURCE_CHANGED, None, now, file_index=file_index)
                return self._finish()
        else:
            state.leaves[start : start + DIGEST_SIZE] = digest
            state.sent.set(idx)
            state.sent_count += 1
            blen = _block_len(size, idx)
            state.sent_bytes += blen
            t.delta_reused_bytes += blen
    if peer.control is not None:
        self._send(peer, DeltaMatch(transfer_id, file_index, seq, tuple(idx for idx, _ in pairs)))
    return self._finish()


def swarm_send_progress(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    sent_bytes: int,
    now: float,
) -> list[TransferAction]:
    """Cập nhật tiến độ gửi ở nguồn gốc A theo dữ liệu peer đã nhận trong nhóm."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_range("sent_bytes", sent_bytes, MAX_FILE_SIZE)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._lookup(device_id, Direction.SEND, transfer_id)
    if found is None:
        return []
    _, t = found
    assert isinstance(t, _Send)
    if file_index >= len(t.offer.files) or t.verified[file_index]:
        return []
    size = t.offer.files[file_index].size
    t.accepted = True
    t.served = True
    t.swarm_bytes[file_index] = max(t.swarm_bytes.get(file_index, 0), min(sent_bytes, size))
    return self._finish()


def swarm_send_complete(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    root: bytes,
    now: float,
) -> list[TransferAction]:
    """Nguồn gốc A đã băm xong file và phát `Complete(merkle_root)` cho peer."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_digest("root", root)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._lookup(device_id, Direction.SEND, transfer_id)
    if found is None:
        return []
    peer, t = found
    assert isinstance(t, _Send)
    if file_index >= len(t.offer.files) or t.verified[file_index]:
        return []
    size = t.offer.files[file_index].size
    n = block_count(size)
    state = t.states.get(file_index)
    if state is None:
        state = _SendFile(n, Bitfield(n), bytearray(), root=root, seeded=False)
        t.states[file_index] = state
        t.served = True
    else:
        state.root = root
    t.swarm_bytes[file_index] = size
    t.accepted = True
    if peer.control is not None:
        self._send(peer, Complete(transfer_id, file_index, root.hex()))
    return self._finish()


def source_checked(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    size: int,
    mtime: int,
    root: bytes,
    now: float,
) -> list[TransferAction]:
    """Kết quả `CheckSource`: `size`, `mtime` (ms) của file nguồn và Merkle root."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_range("size", size, MAX_FILE_SIZE)
    _check_range("mtime", mtime, MAX_SAFE_INTEGER)
    _check_digest("root", root)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._lookup(device_id, Direction.SEND, transfer_id)
    if found is None:
        return []
    peer, t = found
    assert isinstance(t, _Send)
    state = t.states.get(file_index)
    if state is None or not state.checking:
        return []
    state.checking = False
    entry = t.offer.files[file_index]
    if size != entry.size or mtime != entry.mtime:
        self._fail(t, CancelReason.SOURCE_CHANGED, None, now, file_index=file_index)
        return self._finish()
    state.root = root
    if peer.control is not None:
        self._send(peer, Complete(transfer_id, file_index, root.hex()))
    return self._finish()


def source_failed(
    self: TransferEngine, device_id: str, transfer_id: str, file_index: int, changed: bool, now: float
) -> list[TransferAction]:
    """Đọc file nguồn lỗi (`changed=False`) hay file nguồn đã đổi (`changed=True`)."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_bool("changed", changed)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._lookup(device_id, Direction.SEND, transfer_id)
    if found is None:
        return []
    t = found[1]
    if changed:
        self._fail(t, CancelReason.SOURCE_CHANGED, None, now, file_index=file_index)
    else:
        self._fail(t, CancelReason.ERROR, FailureDetail.SOURCE_READ, now, file_index=file_index)
    return self._finish()


def _on_accept(self: TransferEngine, peer: _Peer, msg: Accept) -> None:
    t = peer.transfers.get((Direction.SEND, msg.transfer_id))
    if isinstance(t, _Send):
        t.accepted = True
        n = len(t.offer.files)
        if msg.file_indices is not None:
            valid = tuple(i for i in msg.file_indices if 0 <= i < n)
            if len(valid) == len(msg.file_indices) and len(valid) < n:
                t.selected_indices = frozenset(valid)
                t.total_size = sum(t.offer.files[i].size for i in valid)
        elif msg.excluded_indices is not None:
            excluded = frozenset(i for i in msg.excluded_indices if 0 <= i < n)
            if len(excluded) == len(msg.excluded_indices) and 0 < len(excluded) < n:
                valid = tuple(i for i in range(n) if i not in excluded)
                t.selected_indices = frozenset(valid)
                t.total_size = sum(t.offer.files[i].size for i in valid)
        elif msg.file_bitfield is not None:
            try:
                bf = Bitfield.from_base64(msg.file_bitfield, n)
            except ValueError:
                return
            valid = tuple(i for i in range(n) if i in bf)
            if 0 < len(valid) < n:
                t.selected_indices = frozenset(valid)
                t.total_size = sum(t.offer.files[i].size for i in valid)


def _on_reject(self: TransferEngine, peer: _Peer, msg: Reject) -> None:
    t = peer.transfers.get((Direction.SEND, msg.transfer_id))
    if t is None:
        return
    index = msg.file_index
    if index is not None and index >= len(t.offer.files):
        index = None
    self._end(t, Outcome.REJECTED, reason=msg.reason, by_peer=True, file_index=index, reject=msg)


def _on_cancel(self: TransferEngine, peer: _Peer, msg: Cancel, now: float) -> None:
    t = self._find_any(peer, msg.transfer_id)
    if t is not None:
        self._peer_cancel(t, msg.reason, now)


def _on_verified(self: TransferEngine, peer: _Peer, msg: Verified, now: float) -> None:
    t = peer.transfers.get((Direction.SEND, msg.transfer_id))
    if not isinstance(t, _Send):
        return
    n = len(t.offer.files)
    index = msg.file_index
    if index >= n:
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=None)
        return
    if t.selected_indices is not None and index not in t.selected_indices:
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=index)
        return
    if t.verified[index]:
        return
    state = t.states.get(index)
    if state is None or state.root is None:
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=index)
        return
    if t.selected_indices is not None:
        last_selected = max(t.selected_indices)
        if index == last_selected:
            for j in sorted(t.selected_indices):
                if not t.verified[j]:
                    self._mark_verified(t, j)
        else:
            self._mark_verified(t, index)
        if t.verified_count == len(t.selected_indices):
            self._end(t, Outcome.DONE)
        return
    if index == n - 1:
        # `verified` của file cuối kéo theo mọi file trước: bên nhận đổi tên theo thứ tự.
        for j in range(n):
            if not t.verified[j]:
                self._mark_verified(t, j)
    else:
        self._mark_verified(t, index)
    if t.verified_count == n:
        self._end(t, Outcome.DONE)


def _mark_verified(self: TransferEngine, t: _Send, index: int) -> None:
    t.verified[index] = 1
    t.verified_count += 1
    t.verified_bytes += t.offer.files[index].size
    t.states.pop(index, None)
    t.swarm_bytes.pop(index, None)
    if t.conn is not None and t.conn.file_index == index:
        self._close_conn(t.conn)
    if t.latest is not None and t.latest.file_index == index:
        t.latest = None
        t.retry_at = None
        t.retry_msg = None
    self._report(FileVerified(t.key, index, t.offer.files[index].name))


def _on_resume(self: TransferEngine, peer: _Peer, msg: Resume, now: float) -> None:
    transfer_id, index, seq = msg.transfer_id, msg.file_index, msg.seq
    memo = peer.memory.get(Direction.SEND, transfer_id, now)
    if isinstance(memo, _Tombstone):
        self._send(peer, Cancel(transfer_id, memo.reason))
        return
    t = peer.transfers.get((Direction.SEND, transfer_id))
    if not isinstance(t, _Send):
        self._send(peer, Cancel(transfer_id, CancelReason.UNKNOWN_TRANSFER))
        return
    if seq <= peer.max_seq:
        return  # `resume` cũ hay trùng
    peer.max_seq = seq
    use_stream = t.offer.swarm is None and _stream.peer_supports_stream(self, peer)
    if not use_stream:
        for conn in [c for c in peer.pending if c.seq < seq]:
            self._close_conn(conn)
        if t.conn is not None:
            self._close_conn(t.conn)  # nó phục vụ một `resume` cũ hơn
    t.retry_at = None
    t.retry_msg = None
    files = t.offer.files
    if index >= len(files):
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now)
        return
    size = files[index].size
    n = block_count(size)
    try:
        have = Bitfield.from_base64(msg.bitfield, n)
    except ValueError:
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now)
        return
    t.accepted = True  # `accept` có thể đã mất (protocol §6.3, cột “Gửi”, luật 4)
    if t.verified[index]:
        # Bên nhận đã khởi động lại: gửi lại file đó với trạng thái mới.
        t.verified[index] = 0
        t.verified_count -= 1
        t.verified_bytes -= size
    state = t.states.get(index)
    if state is None:
        state = _SendFile(n, Bitfield(n), bytearray(DIGEST_SIZE * n), seeded=not t.restored)
        t.states[index] = state
        t.served = True
    # O(n) một lần mỗi `resume`, bằng số nguyên lớn (vòng lặp ở C, không lặp từng bit).
    raw = have.to_bytes()
    have_bits = int.from_bytes(raw, "big")
    full = have_bits == ((1 << n) - 1) << (8 * len(raw) - n)
    if t.restored and not state.seeded:
        for j in range(index):
            if not t.verified[j]:
                self._mark_verified(t, j)
        if len(state.leaves) != DIGEST_SIZE * n:
            state.leaves = bytearray(DIGEST_SIZE * n)
        sent_count = have_bits.bit_count()
        sent_bytes = sent_count * BLOCK_SIZE
        if n and (n - 1) in have:
            sent_bytes -= BLOCK_SIZE - _block_len(size, n - 1)
        state.sent = _copy_bitfield(have)
        state.sent_count = sent_count
        state.sent_bytes = sent_bytes
        state.unhashed = _copy_bitfield(have) if have_bits else None
        if not full:
            state.root = None
        state.seeded = True
    elif have_bits & ~int.from_bytes(state.sent.to_bytes(), "big"):
        if t.offer.swarm is not None:
            # Chuyền tay nội bộ: bên nhận có thể đã nhận hợp lệ các khối từ peer khác trong
            # nhóm rồi nối lại về A. Đánh dấu những khối đó là chưa băm tại nhánh 1-1 này để
            # `CheckSource` tự băm bù từ file nguồn trước khi trả `Complete`, tuyệt đối không tin
            # dữ liệu do bên nhận tự khai.
            if len(state.leaves) != DIGEST_SIZE * n:
                state.leaves = bytearray(DIGEST_SIZE * n)
            missing_hashes = state.unhashed if state.unhashed is not None else Bitfield(n)
            for idx in range(n):
                if idx in have and idx not in state.sent:
                    state.sent.set(idx)
                    state.sent_count += 1
                    state.sent_bytes += _block_len(size, idx)
                    missing_hashes.set(idx)
            state.unhashed = missing_hashes
            if not full:
                state.root = None
        else:
            # Bên nhận khai có khối mà bên gửi chưa từng gửi.
            self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=index)
            return
    latest = _Latest(index, seq, have, full)
    t.latest = latest
    if t.paused:
        return
    if use_stream:
        _stream.stream_on_resume(self, peer, t, state, index, seq, have, full, msg.streams)
        return
    _serve_latest(self, peer, t, state, latest)


def _resume_send_now(self: TransferEngine, peer: _Peer, t: _Send) -> None:
    """Nối lại phục vụ ngay cho lượt gửi vừa gỡ `paused` (dùng khi peer không hỗ trợ `pause-v1`)."""
    if t.stream_mode:
        return
    latest = t.latest
    if latest is None or peer.control is None:
        return
    state = t.states.get(latest.file_index)
    if state is None:
        return
    _serve_latest(self, peer, t, state, latest)


def _serve_latest(self: TransferEngine, peer: _Peer, t: _Send, state: _SendFile, latest: _Latest) -> None:
    transfer_id = t.key.transfer_id
    index, seq = latest.file_index, latest.seq
    if latest.full:
        if state.root is not None:
            self._send(peer, Complete(transfer_id, index, state.root.hex()))
        elif state.sent_count == state.n and not state.checking:
            state.checking = True
            unhashed = _copy_bitfield(state.unhashed) if state.unhashed is not None else None
            self._emit(CheckSource(peer.device_id, transfer_id, index, state.leaves, unhashed=unhashed))
        return
    assert peer.control is not None
    control_id, client = peer.control
    if client:
        self._emit(OpenData(peer.device_id, control_id, DataOpen(transfer_id, index, seq)))
        return
    same_seq = [c for c in peer.pending if c.seq == seq]
    chosen: _DataConn | None = None
    for conn in reversed(same_seq):  # kết nối mới nhất thắng
        if conn.key == t.key and conn.file_index == index:
            chosen = conn
            break
    for conn in same_seq:
        if conn is not chosen:
            self._close_conn(conn)
    if chosen is not None:
        self._forget_conn(chosen)
        self._attach_serving(peer, t, chosen.data_id, latest)
