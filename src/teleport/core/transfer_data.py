"""Xử lý kết nối dữ liệu và luồng đọc/ghi từng khối trên `TransferEngine`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from teleport.core.blocks import DIGEST_SIZE, MAX_BLOCKS, block_count
from teleport.core.messages import Cancel, CancelReason, DataOpen, validate_device_id
from teleport.core.transfer_types import (
    CheckSource,
    CloseData,
    CloseDataStreams,
    DataUnreachable,
    Direction,
    ReceiveBlocks,
    SendBlocks,
    TransferAction,
    TransferKey,
    WriteBlock,
    _block_len,
    _check_bool,
    _check_digest,
    _check_id,
    _check_range,
    _ConnKind,
    _copy_bitfield,
    _DataConn,
    _Latest,
    _Peer,
    _Recv,
    _retry_delay,
    _Send,
)

if TYPE_CHECKING:
    from teleport.core.transfer import TransferEngine


def incoming_data(
    self: TransferEngine, device_id: str, data_id: int, msg: DataOpen, now: float
) -> list[TransferAction]:
    """Máy kia mở kết nối dữ liệu `data_id` tới máy này với `data_open` = `msg` (protocol §4.1)."""
    validate_device_id(device_id)
    _check_id("data_id", data_id)
    if not isinstance(msg, DataOpen):
        raise TypeError("msg phải là DataOpen")
    now = self._check_now(now)
    self._check_new_data_id(data_id)
    self._accept_now(now)
    if device_id == self._own_id:
        return []
    peer = self._peers.get(device_id)
    if peer is None or peer.control is None or peer.control[1]:
        # Không có kết nối điều khiển, hoặc sai chiều: chỉ đóng.
        self._emit(CloseData(device_id, data_id))
        return self._finish()
    transfer_id = msg.transfer_id
    t = self._find_any(peer, transfer_id)
    if t is None and (
        TransferKey(device_id, Direction.RECEIVE, transfer_id) in self._suspended
        or TransferKey(device_id, Direction.SEND, transfer_id) in self._suspended
    ):
        self._emit(CloseData(device_id, data_id))  # S1: lượt đã tạm dừng, không `cancel`
    elif t is None:
        tombstone = peer.memory.tombstone(transfer_id, now)
        reason = tombstone.reason if tombstone is not None else CancelReason.UNKNOWN_TRANSFER
        self._send(peer, Cancel(transfer_id, reason))
        self._emit(CloseData(device_id, data_id))
    elif isinstance(t, _Send):
        self._incoming_send(peer, t, data_id, msg, now)
    elif self._recv_matches(t, msg):
        self._attach_receiving(peer, t, data_id, msg)
    else:
        self._emit(CloseData(device_id, data_id))
    return self._finish()


def outgoing_data(
    self: TransferEngine, device_id: str, control_id: int, data_id: int, msg: DataOpen, now: float
) -> list[TransferAction]:
    """`OpenData(device_id, control_id, msg)` đã mở được kết nối `data_id`."""
    validate_device_id(device_id)
    _check_id("control_id", control_id)
    _check_id("data_id", data_id)
    if not isinstance(msg, DataOpen):
        raise TypeError("msg phải là DataOpen")
    now = self._check_now(now)
    self._check_new_data_id(data_id)
    self._accept_now(now)
    if device_id == self._own_id:
        return []
    peer = self._peers.get(device_id)
    t = self._outgoing_target(peer, control_id, msg)
    if peer is None or t is None:
        self._emit(CloseData(device_id, data_id))
        return self._finish()
    if isinstance(t, _Send):
        latest = t.latest
        assert latest is not None
        if t.conn is not None:
            self._close_conn(t.conn)
        self._attach_serving(peer, t, data_id, latest)
    else:
        self._attach_receiving(peer, t, data_id, msg)
    peer.open_failures = 0
    peer.unreachable_reported = False
    return self._finish()


def outgoing_data_failed(
    self: TransferEngine, device_id: str, control_id: int, msg: DataOpen, now: float
) -> list[TransferAction]:
    """`OpenData(device_id, control_id, msg)` thất bại (kể cả hết hạn mở)."""
    import teleport.core.transfer as _transfer

    validate_device_id(device_id)
    _check_id("control_id", control_id)
    if not isinstance(msg, DataOpen):
        raise TypeError("msg phải là DataOpen")
    now = self._check_now(now)
    self._accept_now(now)
    if device_id == self._own_id:
        return []
    peer = self._peers.get(device_id)
    t = self._outgoing_target(peer, control_id, msg)
    if peer is None or t is None:
        return []
    peer.open_failures += 1
    if peer.open_failures >= _transfer.DATA_FAIL_REPORT_AFTER and not peer.unreachable_reported:
        peer.unreachable_reported = True
        self._report(DataUnreachable(device_id))
    t.idle_rounds += 1
    at = now + _retry_delay(t.idle_rounds)
    if isinstance(t, _Send):
        t.retry_at = at
        t.retry_msg = msg
    else:
        t.resume_at = at
    return self._finish()


def data_closed(
    self: TransferEngine, device_id: str, data_id: int, finished: bool, now: float
) -> list[TransferAction]:
    """Kết nối dữ liệu `data_id` đã đóng. `finished` (bên gửi): đã ghi xong mọi khung được yêu cầu."""
    validate_device_id(device_id)
    _check_id("data_id", data_id)
    _check_bool("finished", finished)
    now = self._check_now(now)
    self._accept_now(now)
    conn = self._conns.get(data_id)
    if conn is None or conn.device_id != device_id:
        return []
    peer = self._peers[device_id]
    self._forget_conn(conn)
    if conn.kind is _ConnKind.PENDING:
        return self._finish()
    t = self._transfers[conn.key]
    if t.paused:
        return self._finish()
    if isinstance(t, _Send):
        if finished:
            t.idle_rounds = 0
        elif peer.control is not None and peer.control[1] and self._latest_is(t, conn.file_index, conn.seq):
            t.idle_rounds += 1
            t.retry_at = now + _retry_delay(t.idle_rounds)
            t.retry_msg = DataOpen(t.key.transfer_id, conn.file_index, conn.seq)
    else:
        t.idle_rounds = 0 if conn.progressed else t.idle_rounds + 1
        if t.have_count + len(t.pending) < t.n_f:
            if t.idle_rounds == 0:
                self._request_resume(peer, t, now)
            else:
                t.resume_at = now + _retry_delay(t.idle_rounds)
    return self._finish()


def block_read(
    self: TransferEngine, device_id: str, data_id: int, index: int, digest: bytes, now: float
) -> list[TransferAction]:
    """Bên gửi đã đọc và băm khối `index` để ghi lên kết nối `data_id` (chưa ghi)."""
    validate_device_id(device_id)
    _check_id("data_id", data_id)
    _check_range("index", index, MAX_BLOCKS - 1)
    _check_digest("digest", digest)
    now = self._check_now(now)
    conn = self._conns.get(data_id)
    if conn is None or conn.device_id != device_id or conn.kind is not _ConnKind.SERVING:
        self._accept_now(now)
        self._emit(CloseData(device_id, data_id))
        return self._finish()
    t = self._transfers[conn.key]
    assert isinstance(t, _Send)
    file_index = conn.file_index
    size = t.offer.files[file_index].size
    if index >= block_count(size):
        raise ValueError(f"index {index} ngoài số khối của file {file_index}")
    self._accept_now(now)
    state = t.states.get(file_index)
    if state is None:
        self._close_conn(conn)
        return self._finish()
    start = index * DIGEST_SIZE
    if index in state.sent:
        if state.unhashed is not None and index in state.unhashed:
            state.leaves[start : start + DIGEST_SIZE] = digest
            state.unhashed.clear(index)
            return self._finish()
        if state.leaves[start : start + DIGEST_SIZE] != digest:
            self._fail(t, CancelReason.SOURCE_CHANGED, None, now, file_index=file_index)
        return self._finish()
    state.leaves[start : start + DIGEST_SIZE] = digest
    state.sent.set(index)
    state.sent_count += 1
    state.sent_bytes += _block_len(size, index)
    if state.sent_count == state.n and state.root is None and not state.checking:
        state.checking = True
        unhashed = _copy_bitfield(state.unhashed) if state.unhashed is not None else None
        self._emit(CheckSource(device_id, t.key.transfer_id, file_index, state.leaves, unhashed=unhashed))
    return self._finish()


def block_received(
    self: TransferEngine, device_id: str, data_id: int, index: int, digest: bytes, now: float
) -> list[TransferAction]:
    """Bên nhận đã nhận khối `index` trên `data_id`, payload khớp `digest` (chưa ghi)."""
    import teleport.core.transfer as _transfer

    validate_device_id(device_id)
    _check_id("data_id", data_id)
    _check_range("index", index, MAX_BLOCKS - 1)
    _check_digest("digest", digest)
    now = self._check_now(now)
    self._accept_now(now)
    conn = self._receiving_conn(device_id, data_id)
    if conn is None:
        self._emit(CloseData(device_id, data_id))
        return self._finish()
    t = self._transfers[conn.key]
    assert isinstance(t, _Recv)
    peer = self._peers[device_id]
    if index >= t.n_f or index <= conn.cursor:
        self._bad_block(peer, t, now)
        return self._finish()
    if index in t.bits or index in t.pending:
        conn.cursor = index  # khối trùng: bỏ qua, không đổi bộ đếm khối sai
        return self._finish()
    if index > t.hw + 1:
        self._bad_block(peer, t, now)
        return self._finish()
    t.bad_count = 0
    start = index * DIGEST_SIZE
    t.leaves[start : start + DIGEST_SIZE] = digest
    self._emit(WriteBlock(device_id, t.key.transfer_id, t.file_index, index))
    t.pending.add(index)
    t.pending_bytes += _block_len(t.size_f, index)
    t.unbatched.append((index, digest))
    t.hw = max(t.hw, index)
    conn.cursor = index
    conn.progressed = True
    if len(t.unbatched) >= _transfer.SYNC_EVERY or t.have_count + len(t.pending) == t.n_f:
        self._push_batch(peer, t)
    return self._finish()


def block_bad(self: TransferEngine, device_id: str, data_id: int, now: float) -> list[TransferAction]:
    """Bên nhận gặp khối sai trên `data_id` (header sai hay hash sai)."""
    validate_device_id(device_id)
    _check_id("data_id", data_id)
    now = self._check_now(now)
    self._accept_now(now)
    conn = self._receiving_conn(device_id, data_id)
    if conn is None:
        self._emit(CloseData(device_id, data_id))
        return self._finish()
    t = self._transfers[conn.key]
    assert isinstance(t, _Recv)
    self._bad_block(self._peers[device_id], t, now)
    return self._finish()


def _register(self: TransferEngine, conn: _DataConn) -> None:
    self._conns[conn.data_id] = conn


def _forget_conn(self: TransferEngine, conn: _DataConn) -> None:
    """Quên kết nối (không phát `CloseData`): gỡ khỏi bảng, khỏi danh sách chờ hay khỏi lượt."""
    self._conns.pop(conn.data_id, None)
    if conn.kind is _ConnKind.PENDING:
        pending = self._peers[conn.device_id].pending
        if conn in pending:
            pending.remove(conn)
        return
    t = self._transfers.get(conn.key)
    if t is not None and t.conn is conn:
        t.conn = None


def _close_conn(self: TransferEngine, conn: _DataConn) -> None:
    self._forget_conn(conn)
    self._emit(CloseData(conn.device_id, conn.data_id))


def _drop_data(self: TransferEngine, peer: _Peer) -> None:
    """Đóng mọi kết nối dữ liệu của thiết bị và bỏ mọi lịch đã hẹn (đổi hay mất kết nối điều khiển)."""
    for conn in list(peer.pending):
        self._close_conn(conn)
    for t in peer.transfers.values():
        if t.conn is not None:
            self._close_conn(t.conn)
        if t.stream_mode:
            t.stream_seq = 0
            t.stream_retry_msg = None
            if isinstance(t, _Send):
                t.stream_files_sent.clear()
            self._emit(CloseDataStreams(peer.device_id, t.key.transfer_id))
        if isinstance(t, _Send):
            t.retry_at = None
            t.retry_msg = None
        else:
            t.resume_at = None
            t.open_wait_at = None


def _attach_serving(self: TransferEngine, peer: _Peer, t: _Send, data_id: int, latest: _Latest) -> None:
    conn = _DataConn(data_id, peer.device_id, t.key, _ConnKind.SERVING, latest.file_index, latest.seq)
    self._register(conn)
    t.conn = conn
    size = t.offer.files[latest.file_index].size
    self._emit(
        SendBlocks(
            peer.device_id,
            data_id,
            t.key.transfer_id,
            latest.file_index,
            size,
            _copy_bitfield(latest.have),
        )
    )


def _attach_receiving(self: TransferEngine, peer: _Peer, t: _Recv, data_id: int, msg: DataOpen) -> None:
    if t.conn is not None:
        self._close_conn(t.conn)
    conn = _DataConn(data_id, peer.device_id, t.key, _ConnKind.RECEIVING, msg.file_index, msg.resume_seq)
    self._register(conn)
    t.conn = conn
    t.open_wait_at = None  # `data_open` đã tới: hết chờ
    t.resume_at = None  # `data_open` tới muộn sau khi `tick` đã hẹn `resume` mới: hủy hẹn
    self._emit(ReceiveBlocks(peer.device_id, data_id, t.key.transfer_id, t.file_index, t.size_f))


def _incoming_send(
    self: TransferEngine, peer: _Peer, t: _Send, data_id: int, msg: DataOpen, now: float
) -> None:
    """`data_open` tới bên gửi là server (protocol §4.1)."""
    import teleport.core.transfer as _transfer

    seq = msg.resume_seq
    if t.paused or msg.file_index >= len(t.offer.files) or seq < peer.max_seq:
        self._emit(CloseData(peer.device_id, data_id))
        return
    if seq == peer.max_seq:
        latest = t.latest
        if self._latest_is(t, msg.file_index, seq) and latest is not None and not latest.full:
            if t.conn is not None:
                self._close_conn(t.conn)
            self._attach_serving(peer, t, data_id, latest)
        else:
            self._emit(CloseData(peer.device_id, data_id))
        return
    # `data_open` tới trước `resume`: chờ, có trần mỗi thiết bị.
    while len(peer.pending) >= _transfer.MAX_PENDING_DATA:
        if not peer.pending:
            self._emit(CloseData(peer.device_id, data_id))
            return
        oldest = min(peer.pending, key=lambda c: c.seq)
        if seq <= oldest.seq:
            self._emit(CloseData(peer.device_id, data_id))
            return
        self._close_conn(oldest)
    conn = _DataConn(
        data_id,
        peer.device_id,
        t.key,
        _ConnKind.PENDING,
        msg.file_index,
        seq,
        deadline=now + _transfer.DATA_OPEN_WAIT,
    )
    self._register(conn)
    peer.pending.append(conn)
