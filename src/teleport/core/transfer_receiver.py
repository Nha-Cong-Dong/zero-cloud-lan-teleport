"""Luồng nghiệp vụ bên nhận trên `TransferEngine`."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from teleport.core import transfer_stream as _stream
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import DIGEST_SIZE, MAX_BLOCKS, block_count
from teleport.core.messages import (
    MAX_OFFER_FILES,
    Accept,
    Cancel,
    CancelReason,
    Complete,
    DataOpen,
    DeltaMatch,
    DeltaProbe,
    Offer,
    Reject,
    RejectReason,
    Resume,
    Verified,
    validate_device_id,
    validate_transfer_id,
)
from teleport.core.transfer_types import (
    _CREATE_TEMP_DETAILS,
    AskUser,
    CheckDelta,
    CheckSpace,
    ClearBlocks,
    CreateTemp,
    DeltaMatched,
    Direction,
    DiskOp,
    FailureDetail,
    FileVerified,
    Finalize,
    OpenData,
    OpenPart,
    Outcome,
    PrepareDelta,
    Reread,
    SyncPart,
    TransferAction,
    TransferKey,
    WriteBlock,
    _block_len,
    _check_bad,
    _check_bool,
    _check_digest,
    _check_id,
    _check_optional_size,
    _check_range,
    _clean_offer_names,
    _DoneMemo,
    _manifest_digest,
    _Peer,
    _Phase,
    _Recv,
    _RejectMemo,
    _Send,
    _Tombstone,
    check_offer,
)

if TYPE_CHECKING:
    from teleport.core.transfer import TransferEngine


def space_checked(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    free_bytes: int | None,
    max_file_size: int | None,
    now: float,
    *,
    check_id: int | None = None,
) -> list[TransferAction]:
    """Kết quả `CheckSpace` (`free_bytes` thô; None: không biết).

    `check_id` là `CheckSpace.check_id` của lần kiểm; khác lần kiểm mới nhất của lượt (đã có
    `recheck_space` sau đó) → `[]`. None coi như khớp. Lượt đang hỏi người dùng mà đang kiểm
    lại: thiếu chỗ hay vượt trần → từ chối như lần kiểm đầu; đủ → thôi kiểm lại, không hỏi lại,
    và nếu người dùng đã bấm Nhận trong lúc chờ thì chấp nhận ngay như `decide(True)`.
    """
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    free_bytes = _check_optional_size("free_bytes", free_bytes)
    max_file_size = _check_optional_size("max_file_size", max_file_size)
    check_id = _check_optional_size("check_id", check_id)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._lookup(device_id, Direction.RECEIVE, transfer_id)
    if found is None:
        return []
    peer, t = found
    if not isinstance(t, _Recv) or not (
        t.phase is _Phase.CHECKING or (t.phase is _Phase.ASKING and t.rechecking)
    ):
        return []
    if check_id is not None and check_id != t.check_id:
        return []  # kết quả của lần kiểm cũ (thư mục nhận trước `recheck_space`)
    promised = self.promised_bytes()
    if t.phase is _Phase.ASKING:
        promised -= t.total_size  # lượt đang hỏi đã tính chính nó vào phần đã hứa
    free = None if free_bytes is None else max(0, free_bytes - promised)
    rej = check_offer(t.offer, free_bytes=free, max_file_size=max_file_size)
    if rej is not None:
        self._reject(peer, t, rej, now)
    elif t.phase is _Phase.CHECKING:
        t.phase = _Phase.ASKING
        self._emit(AskUser(device_id, transfer_id, t.offer, t.names))
    else:
        t.rechecking = False
        if t.accept_pending:
            t.accept_pending = False
            self._accept_offer(peer, t, now)
    return self._finish()


def recheck_space(self: TransferEngine, now: float) -> list[TransferAction]:
    """Thư mục nhận vừa đổi: kiểm lại chỗ trống cho mọi `offer` đang kiểm hay đang hỏi.

    Lượt đang kiểm: `CheckSpace` mới (kết quả của lần cũ bị bỏ). Lượt đang hỏi người dùng:
    `CheckSpace` mới, không `AskUser` lại; hộp hỏi giữ nguyên, Nhận trong lúc chờ kết quả chỉ
    được ghi lại (`decide`). Lượt đang xếp hàng được kiểm khi tới lượt. Bên gọi chỉ đổi thư mục
    khi không còn lượt nhận đã chấp nhận (`has_accepted_receives`), nên phần đã hứa không đổi.
    """
    now = self._check_now(now)
    self._accept_now(now)
    for t in self._transfers.values():
        if not isinstance(t, _Recv):
            continue
        if t.phase is _Phase.CHECKING:
            self._emit_check_space(t)
        elif t.phase is _Phase.ASKING:
            t.rechecking = True
            self._emit_check_space(t)
    return self._finish()


def decide(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    accept: bool,
    now: float,
    *,
    file_indices: Sequence[int] | None = None,
) -> list[TransferAction]:
    """Người dùng (hoặc `--yes`) trả lời `AskUser`.

    Đang kiểm lại chỗ trống (`recheck_space`): nhận → chỉ ghi lại, chấp nhận khi kết quả đủ chỗ
    (`space_checked`), bỏ nếu kết quả là từ chối; không nhận → từ chối ngay.
    `file_indices` (nếu khác None, `selective-v1`): chỉ nhận tập con các chỉ số tệp được chọn.
    """
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_bool("accept", accept)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._lookup(device_id, Direction.RECEIVE, transfer_id)
    if found is None:
        return []
    peer, t = found
    if not isinstance(t, _Recv) or t.phase is not _Phase.ASKING:
        return []
    if accept and file_indices is not None:
        n_files = len(t.offer.files)
        cleaned = sorted({int(i) for i in file_indices})
        if any(i < 0 or i >= n_files for i in cleaned):
            raise ValueError("file_indices chứa chỉ số nằm ngoài phạm vi lời mời")
        if not cleaned:
            accept = False
        elif len(cleaned) < n_files:
            t.selected_indices = tuple(cleaned)
            t.total_size = sum(t.offer.files[i].size for i in cleaned)
        else:
            t.selected_indices = None
    if not accept:
        self._reject(peer, t, Reject(transfer_id, RejectReason.USER), now)
    elif t.rechecking:
        t.accept_pending = True
    else:
        self._accept_offer(peer, t, now)
    return self._finish()


def temp_created(self: TransferEngine, device_id: str, transfer_id: str, now: float) -> list[TransferAction]:
    """`CreateTemp` của lượt nhận đã xong: thư mục tạm và `transfer.json` đã bền.

    Có kết nối điều khiển → gửi `accept` rồi `resume` đang giữ; không có → chờ `control_up`.
    Lượt lạ, đã kết thúc hay đã `temp_created` → `[]`.
    """
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is None or found[1].created:
        return []
    peer, t = found
    t.created = True
    if peer.control is not None:
        self._send(peer, t.make_accept())
        if t.stream_mode:
            _stream.stream_fill_pipeline(self, peer, t, now)
        elif not t.delta_pending and (not t.swarm_active or t.n_f == 0 or t.have_count == t.n_f):
            self._request_resume(peer, t, now)
    return self._finish()


def delta_done(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    matched: Sequence[tuple[int, bytes]],
    part_blocks: int,
    now: float,
) -> list[TransferAction]:
    """Hoàn tất chuẩn bị delta cho `file_index`: đánh dấu khối đã chép vào `.part`, rồi xin `resume`."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_range("part_blocks", part_blocks, MAX_BLOCKS)
    if isinstance(matched, str | bytes) or not isinstance(matched, Sequence):
        raise TypeError("matched phải là dãy cặp (index, digest)")
    pairs: list[tuple[int, bytes]] = []
    for item in matched:
        if not isinstance(item, list | tuple) or len(item) != 2:
            raise ValueError("mỗi phần tử của matched phải là cặp (index, digest)")
        idx, digest = item
        _check_range("index", idx, max(part_blocks - 1, 0))
        if part_blocks == 0:
            raise ValueError("matched phải rỗng khi part_blocks == 0")
        pairs.append((idx, _check_digest("digest", digest)))
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is None:
        return []
    peer, t = found
    if t.stream_mode:
        _stream.stream_delta_done(self, peer, t, file_index, pairs, part_blocks, now)
        return self._finish()
    if not t.delta_pending or t.file_index != file_index:
        return []
    if part_blocks > t.n_f:
        raise ValueError(f"part_blocks ({part_blocks}) vượt số khối của file ({t.n_f})")
    t.delta_pending = False
    t.hw = max(t.hw, part_blocks - 1)
    for idx, digest in pairs:
        if idx not in t.bits:
            t.bits.set(idx)
            start = idx * DIGEST_SIZE
            t.leaves[start : start + DIGEST_SIZE] = digest
            blen = _block_len(t.size_f, idx)
            t.have_count += 1
            t.have_bytes += blen
            t.delta_reused_bytes += blen
    if not t.swarm_active or t.n_f == 0 or t.have_count == t.n_f:
        self._request_resume(peer, t, now)
    return self._finish()


def synced(
    self: TransferEngine, device_id: str, transfer_id: str, file_index: int, token: int, now: float
) -> list[TransferAction]:
    """`SyncPart` có `token` đã `fsync` xong: bật bit các khối của lô."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_id("token", token)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is None:
        return []
    peer, t = found
    if t.stream_mode:
        _stream.stream_synced(self, peer, t, file_index, token, now)
        return self._finish()
    if file_index != t.file_index or token not in t.batches:
        return []
    for index, _digest in t.batches.pop(token):
        length = _block_len(t.size_f, index)
        t.bits.set(index)
        t.have_count += 1
        t.have_bytes += length
        t.pending.discard(index)
        t.pending_bytes -= length
    if t.want_resume and not t.paused and not t.batches and peer.control is not None and t.created:
        # `resume` đã được xin (đồng bộ lại, khối sai…) nhưng phải chờ `fsync`: gửi ở `synced`
        # cuối cùng, kể cả khi đủ bit (protocol §6.3: bên nhận gửi `resume` trên kết nối mới, để
        # `cancel` của bên gửi bị mất được trả lại). Đủ bit thì không mở kết nối dữ liệu.
        self._send_resume(peer, t, now)
    if t.have_count == t.n_f:
        self._maybe_reread(peer, t)  # chưa có root thì chờ `complete`, không gửi gì thêm (D5)
    return self._finish()


def reread_done(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    bad: Sequence[int],
    root: bytes | None,
    now: float,
) -> list[TransferAction]:
    """Kết quả `Reread`: `bad` = khối có hash trên đĩa khác `leaves`; `root` chỉ khi `bad` rỗng."""
    import teleport.core.transfer as _transfer

    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    bad_blocks = _check_bad(bad)
    if root is None:
        if not bad_blocks:
            raise ValueError("bad rỗng thì phải có root")
    else:
        _check_digest("root", root)
        if bad_blocks:
            raise ValueError("bad khác rỗng thì root phải là None")
    now = self._check_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is not None and found[1].stream_mode:
        self._accept_now(now)
        _stream.stream_reread_done(self, found[0], found[1], file_index, bad_blocks, root, now)
        return self._finish()
    if found is None or file_index != found[1].file_index or not found[1].rereading:
        self._accept_now(now)
        return []
    peer, t = found
    if bad_blocks and bad_blocks[-1] >= t.n_f:
        raise ValueError(f"bad có chỉ số ngoài số khối của file {file_index}")
    self._accept_now(now)
    t.rereading = False
    if bad_blocks:
        cleared: list[int] = []
        for index in bad_blocks:
            if index in t.bits:
                t.bits.clear(index)
                t.have_count -= 1
                t.have_bytes -= _block_len(t.size_f, index)
                cleared.append(index)
        if cleared:
            self._emit(ClearBlocks(device_id, transfer_id, file_index, tuple(cleared)))
    elif root != t.root:
        t.bits = Bitfield(t.n_f)
        t.have_count = 0
        t.have_bytes = 0
        self._emit(ClearBlocks(device_id, transfer_id, file_index, None))
    else:
        t.finalizing = True
        entry = t.offer.files[file_index]
        self._emit(
            Finalize(
                device_id,
                transfer_id,
                file_index,
                t.names[file_index],
                entry.mtime,
                rel_path=entry.rel_path,
                is_dir=entry.is_dir,
            )
        )
        return self._finish()
    t.verify_failures += 1
    if t.verify_failures > _transfer.MAX_VERIFY_FAILURES:
        self._fail(t, CancelReason.ERROR, FailureDetail.VERIFY_FAILED, now, file_index=file_index)
    else:
        t.swarm_active = False
        self._request_resume(peer, t, now)
    return self._finish()


def swarm_block_flushed(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    file_index: int,
    index: int,
    digest: bytes,
    now: float,
) -> list[TransferAction]:
    """Khối `index` của lượt nhận nhóm đã được xếp tuần tự để ghi xuống `.part`."""
    import teleport.core.transfer as _transfer

    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    _check_range("index", index, MAX_BLOCKS - 1)
    _check_digest("digest", digest)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is None:
        return []
    peer, t = found
    if file_index != t.file_index or index >= t.n_f:
        return []
    if index in t.bits or index in t.pending:
        return []
    if index > t.hw + 1:
        raise ValueError(f"swarm_block_flushed nhận khối {index} vượt quá hw + 1 ({t.hw + 1})")
    t.bad_count = 0
    start = index * DIGEST_SIZE
    t.leaves[start : start + DIGEST_SIZE] = digest
    self._emit(WriteBlock(device_id, transfer_id, file_index, index))
    t.pending.add(index)
    t.pending_bytes += _block_len(t.size_f, index)
    t.unbatched.append((index, digest))
    t.hw = max(t.hw, index)
    if len(t.unbatched) >= _transfer.SYNC_EVERY or t.have_count + len(t.pending) == t.n_f:
        self._push_batch(peer, t)
    return self._finish()


def swarm_fallback_to_direct(
    self: TransferEngine, device_id: str, transfer_id: str, now: float
) -> list[TransferAction]:
    """Rút khỏi chế độ nhóm cho lượt nhận `transfer_id` và quay về luồng `Resume` 1-1."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is None:
        return []
    peer, t = found
    if not t.swarm_active:
        return []
    t.swarm_active = False
    if t.created and not t.delta_pending and not t.rereading and not t.finalizing:
        self._request_resume(peer, t, now)
    return self._finish()


def finalized(
    self: TransferEngine, device_id: str, transfer_id: str, file_index: int, name: str, now: float
) -> list[TransferAction]:
    """`Finalize` xong: file đã mang tên thật `name` (có thể đã đánh số)."""
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    _check_range("file_index", file_index, MAX_OFFER_FILES - 1)
    if not isinstance(name, str):
        raise TypeError("name phải là chuỗi")
    if not name:
        raise ValueError("name không được rỗng")
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is not None and found[1].stream_mode:
        _stream.stream_finalized(self, found[0], found[1], file_index, name, now)
        return self._finish()
    if found is None or file_index != found[1].file_index or not found[1].finalizing:
        return []
    peer, t = found
    t.finalizing = False
    if peer.control is not None:
        self._send(peer, Verified(transfer_id, file_index))
    self._report(FileVerified(t.key, file_index, name))
    t.verified_bytes += t.size_f
    n = len(t.offer.files)
    next_idx = t.next_selected_index(file_index)
    if next_idx is not None:
        self._start_file(peer, t, next_idx, now)
        return self._finish()
    t.file_index = n
    t.have_count = t.have_bytes = 0
    self._end(t, Outcome.DONE)
    self._remember(
        peer,
        Direction.RECEIVE,
        transfer_id,
        _DoneMemo(n, _manifest_digest(t.offer), now, self._order()),
    )
    return self._finish()


def storage_failed(
    self: TransferEngine,
    device_id: str,
    transfer_id: str,
    op: DiskOp,
    now: float,
    *,
    detail: FailureDetail | None = None,
    file_index: int | None = None,
) -> list[TransferAction]:
    """Thao tác đĩa `op` của lượt nhận bị lỗi: dừng lượt (`cancel{error}`).

    `detail` là nguyên nhân ghi vào `TransferEnded.detail`: None (= `DISK`), `DISK`, hoặc
    (chỉ với `op` là `CREATE_TEMP`) `TEMP_EXISTS` (thư mục tạm của lượt đã có sẵn) hay
    `RECEIVE_DIR_MISSING` (thư mục nhận đã mất, không tạo lại được). Giá trị khác →
    ValueError. Trên dây vẫn là `cancel{error}`.
    """
    validate_device_id(device_id)
    validate_transfer_id(transfer_id)
    if not isinstance(op, DiskOp):
        raise ValueError("op phải là DiskOp")
    if detail is None:
        detail = FailureDetail.DISK
    elif isinstance(detail, FailureDetail) and detail in _CREATE_TEMP_DETAILS:  # chuỗi thường không lọt
        if op is not DiskOp.CREATE_TEMP:
            raise ValueError(f"detail {detail.name} chỉ đi với op CREATE_TEMP")
    elif detail is not FailureDetail.DISK:
        raise ValueError("detail phải là None, FailureDetail.DISK, TEMP_EXISTS hoặc RECEIVE_DIR_MISSING")
    now = self._check_now(now)
    self._accept_now(now)
    found = self._running_recv(device_id, transfer_id)
    if found is None:
        return []
    t = found[1]
    if op is DiskOp.CREATE_TEMP:
        t.owns_temp = False  # không tạo được thì không phải của lượt này: không xóa
    failed_index = t.file_index if file_index is None else file_index
    self._fail(t, CancelReason.ERROR, detail, now, file_index=failed_index)
    return self._finish()


def _on_offer(self: TransferEngine, peer: _Peer, msg: Offer, now: float) -> None:
    """`offer` (protocol §6.3, cột “Nhận”, luật 1–4, 8, 9)."""
    import teleport.core.transfer as _transfer

    transfer_id = msg.transfer_id
    memo = peer.memory.get(Direction.RECEIVE, transfer_id, now)
    if isinstance(memo, _Tombstone):
        self._send(peer, Cancel(transfer_id, memo.reason))
        return
    t = peer.transfers.get((Direction.RECEIVE, transfer_id))
    if isinstance(t, _Recv) and t.offer.files != msg.files:
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now)
        return
    if isinstance(memo, _DoneMemo) and _manifest_digest(msg) != memo.manifest_digest:
        self._fail_done(peer, transfer_id, now)
        return
    if isinstance(memo, _RejectMemo):
        self._send(peer, memo.reject)
        return
    if isinstance(t, _Recv):
        if t.phase is _Phase.RUNNING and t.created:
            self._send(peer, t.make_accept())
            if (
                not t.stream_mode
                and not t.delta_pending
                and not t.sent_resume
                and not t.want_resume
                and t.resume_at is None
                and (not t.swarm_active or t.n_f == 0 or t.have_count == t.n_f)
            ):
                self._request_resume(peer, t, now)
        return  # đang chờ người dùng, đang xếp hàng hay chưa `temp_created`: im lặng
    if isinstance(memo, _DoneMemo):
        self._send(peer, Accept(transfer_id))
        return
    if (Direction.SEND, transfer_id) in peer.transfers or isinstance(
        peer.memory.get(Direction.SEND, transfer_id, now), _Tombstone
    ):
        # `transfer_id` trùng lượt chiều ngược lại với cùng thiết bị.
        self._send(peer, Cancel(transfer_id, CancelReason.ERROR))
        stone = _Tombstone(CancelReason.ERROR, False, now, self._order())
        self._remember(peer, Direction.RECEIVE, transfer_id, stone)
        return
    if not self._receiving:
        self._send(peer, Reject(transfer_id, RejectReason.NOT_RECEIVING))
        return
    if len(peer.offers) >= _transfer.MAX_QUEUED_OFFERS:
        self._send(peer, Reject(transfer_id, RejectReason.BUSY))
        return
    new = _Recv(
        key=TransferKey(peer.device_id, Direction.RECEIVE, transfer_id),
        offer=msg,
        names=_clean_offer_names(msg.files),
        total_size=sum(entry.size for entry in msg.files),
        swarm_active=self._swarm_enabled and msg.swarm is not None,
    )
    self._add_transfer(peer, new)
    becomes_head = peer.running is None and not peer.offers
    peer.offers.append(new)
    if becomes_head:
        self._check_space(peer, new)


def _check_space(self: TransferEngine, peer: _Peer, t: _Recv) -> None:
    t.phase = _Phase.CHECKING
    self._emit_check_space(t)


def _emit_check_space(self: TransferEngine, t: _Recv) -> None:
    """`CheckSpace` với `check_id` mới; kết quả của mọi lần kiểm trước của lượt bị bỏ."""
    t.check_id = self._next_check_id
    self._next_check_id += 1
    self._emit(CheckSpace(t.key.device_id, t.key.transfer_id, t.total_size, t.check_id))


def _accept_offer(self: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Chấp nhận `offer` đang hỏi (người dùng đã nhận, đủ chỗ trên thư mục nhận hiện tại)."""
    peer.offers.remove(t)
    t.phase = _Phase.RUNNING
    peer.running = t
    t.owns_temp = True
    self._emit(CreateTemp(peer.device_id, t.key.transfer_id, t.offer))
    if not t.swarm_active and _stream.peer_supports_stream(self, peer):
        _stream.stream_init_recv(self, peer, t, now)
    else:
        self._start_file(peer, t, t.first_selected_index(), now)  # `accept` và `resume` chờ `temp_created`


def _advance_queue(self: TransferEngine, peer: _Peer) -> None:
    """Không còn lượt đang chạy và hàng không có đầu: `offer` xếp hàng cũ nhất được xét."""
    if peer.running is None and peer.offers and peer.offers[0].phase is _Phase.QUEUED:
        self._check_space(peer, peer.offers[0])


def _fail_done(self: TransferEngine, peer: _Peer, transfer_id: str, now: float) -> None:
    """Lỗi khi so với `offer` của lượt nhận đã xong: không còn gì để hủy, chỉ trả
    `cancel{error}` và nhớ bia mộ đè lên (protocol §6.3)."""
    self._send(peer, Cancel(transfer_id, CancelReason.ERROR))
    stone = _Tombstone(CancelReason.ERROR, False, now, self._order())
    self._remember(peer, Direction.RECEIVE, transfer_id, stone)


def _on_complete(self: TransferEngine, peer: _Peer, msg: Complete, now: float) -> None:
    """`complete` (protocol §6.3, cột “Nhận”, luật 1, 5, 6, 7; §4.4)."""
    transfer_id, index = msg.transfer_id, msg.file_index
    memo = peer.memory.get(Direction.RECEIVE, transfer_id, now)
    if isinstance(memo, _Tombstone):
        self._send(peer, Cancel(transfer_id, memo.reason))
        return
    t = peer.transfers.get((Direction.RECEIVE, transfer_id))
    if isinstance(t, _Recv) and (t.phase is not _Phase.RUNNING or not t.created):
        # Luật 5; chưa `temp_created` thì máy gửi chưa thể có `accept`/`resume` nào của lượt.
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now)
        return
    if isinstance(memo, _DoneMemo):
        if index < memo.n_files:
            self._send(peer, Verified(transfer_id, index))
        else:
            self._fail_done(peer, transfer_id, now)  # `file_index` không nhỏ hơn số file
        return
    if not isinstance(t, _Recv):
        self._send(peer, Cancel(transfer_id, CancelReason.UNKNOWN_TRANSFER))
        return
    if t.stream_mode:
        _stream.stream_on_complete(self, peer, t, msg, now)
        return
    if index < t.file_index:
        self._send(peer, Verified(transfer_id, index))
        return
    if index >= len(t.offer.files):
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=None)
        return
    root = bytes.fromhex(msg.merkle_root)
    if index > t.file_index or (t.root is not None and t.root != root):
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now)
        return
    t.root = root
    self._maybe_reread(peer, t)


def _on_delta_probe(self: TransferEngine, peer: _Peer, msg: DeltaProbe, now: float) -> None:
    transfer_id = msg.transfer_id
    memo = peer.memory.get(Direction.SEND, transfer_id, now)
    if isinstance(memo, _Tombstone):
        self._send(peer, Cancel(transfer_id, memo.reason))
        return
    t = peer.transfers.get((Direction.SEND, transfer_id))
    if not isinstance(t, _Send) or not t.offer.delta:
        return
    if msg.file_index >= len(t.offer.files):
        self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=None)
        return
    n = block_count(t.offer.files[msg.file_index].size)
    for idx, _ in msg.hashes:
        if idx >= n:
            self._fail(t, CancelReason.ERROR, FailureDetail.PROTOCOL, now, file_index=msg.file_index)
            return
    t.accepted = True
    self._emit(CheckDelta(peer.device_id, transfer_id, msg.file_index, msg.seq, msg.hashes))


def _on_delta_match(self: TransferEngine, peer: _Peer, msg: DeltaMatch) -> None:
    t = peer.transfers.get((Direction.RECEIVE, msg.transfer_id))
    if not isinstance(t, _Recv) or t.phase is not _Phase.RUNNING:
        return
    if t.stream_mode:
        _stream.stream_on_delta_match(self, peer, t, msg.file_index, msg.seq, msg.matched)
        return
    if not t.delta_pending or t.file_index != msg.file_index:
        return
    self._emit(DeltaMatched(peer.device_id, msg.transfer_id, msg.file_index, msg.seq, msg.matched))


def _start_file(self: TransferEngine, peer: _Peer, t: _Recv, index: int, now: float) -> None:
    """Bắt đầu nhận file `index`: `OpenPart`, chuẩn bị delta (nếu bật) hoặc xin `resume` ngay."""
    t.resume_at = None
    t.file_index = index
    entry = t.offer.files[index]
    size = entry.size
    n = block_count(size)
    self._emit(OpenPart(peer.device_id, t.key.transfer_id, index, size))
    t.size_f = size
    t.n_f = n
    t.bits = Bitfield(n)
    t.leaves = bytearray(DIGEST_SIZE * n)
    t.have_count = 0
    t.have_bytes = 0
    t.pending = set()
    t.pending_bytes = 0
    t.unbatched = []
    t.batches = {}
    t.hw = -1
    t.root = None
    t.bad_count = 0
    t.verify_failures = 0
    t.idle_rounds = 0
    t.rereading = False
    t.finalizing = False
    import teleport.core.transfer as _transfer

    if self._delta_enabled and t.offer.delta and size >= _transfer.DELTA_MIN_FILE_SIZE and not entry.is_dir:
        t.delta_pending = True
        self._emit(PrepareDelta(peer.device_id, t.key.transfer_id, index, entry))
    else:
        t.delta_pending = False
        if not t.swarm_active or n == 0 or t.have_count == n:
            self._request_resume(peer, t, now)


def _request_resume(self: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Xin `resume` ngay: đóng kết nối dữ liệu của lượt, `fsync` phần còn lại rồi mới gửi.

    Từ lúc này `resume` cũ hết hiệu lực (`last_resume = None`): trong lúc chờ `fsync`, kết nối
    dữ liệu của `resume` cũ bị từ chối, nên không có khối mới tới và `resume` mới không xin lại
    khối đã ghi (protocol §4.1, §4.3).
    """
    if t.paused:
        return
    t.resume_at = None
    t.open_wait_at = None
    t.last_resume = None
    if t.conn is not None:
        self._close_conn(t.conn)
    if t.unbatched:
        self._push_batch(peer, t)
    t.want_resume = True
    if peer.control is not None and not t.batches and t.created and not t.delta_pending:
        self._send_resume(peer, t, now)  # chưa `temp_created` hay đang delta: giữ lại


def _send_resume(self: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Gửi `resume` cho file hiện tại. Thiếu khối: là client thì mở kết nối dữ liệu; là server
    thì chờ `data_open` khớp tới `now + DATA_OPEN_WAIT` (quá hạn ở `tick` → hẹn `resume` mới
    theo lịch §6.2), để bên gửi đã ghi xong vào một kết nối bị cắt trước khi tới đây không làm
    lượt treo (protocol §4.1).
    """
    import teleport.core.transfer as _transfer

    assert peer.control is not None
    if t.conn is not None:
        self._close_conn(t.conn)  # phòng thủ: `resume` mới thay kết nối của `resume` cũ
    seq = peer.next_seq
    peer.next_seq += 1
    full = t.have_count == t.n_f
    transfer_id = t.key.transfer_id
    self._send(peer, Resume(transfer_id, t.file_index, seq, t.bits.to_base64()))
    t.last_resume = (t.file_index, seq, full)
    t.sent_resume = True
    t.want_resume = False
    t.open_wait_at = None
    control_id, client = peer.control
    if full:
        return
    if client:
        self._emit(OpenData(peer.device_id, control_id, DataOpen(transfer_id, t.file_index, seq)))
    else:
        t.open_wait_at = now + _transfer.DATA_OPEN_WAIT


def _push_batch(self: TransferEngine, peer: _Peer, t: _Recv) -> None:
    """Đẩy lô khối đã ghi mà chưa vào lô: `SyncPart` với token mới."""
    token = self._next_token
    self._next_token += 1
    batch = t.unbatched
    t.unbatched = []
    t.batches[token] = batch
    self._emit(SyncPart(peer.device_id, t.key.transfer_id, t.file_index, token, tuple(batch)))


def _bad_block(self: TransferEngine, peer: _Peer, t: _Recv, now: float) -> None:
    """Khối sai trên kết nối hiện tại: đóng, đếm, quá trần thì hủy, không thì xin `resume` ngay."""
    import teleport.core.transfer as _transfer

    t.bad_count += 1
    if t.conn is not None:
        self._close_conn(t.conn)
    if t.bad_count > _transfer.MAX_BAD_BLOCKS:
        self._fail(t, CancelReason.ERROR, FailureDetail.CORRUPT_BLOCKS, now, file_index=t.file_index)
    else:
        self._request_resume(peer, t, now)


def _maybe_reread(self: TransferEngine, peer: _Peer, t: _Recv) -> None:
    """Đủ bit, có root, không còn khối chờ `fsync`, chưa đọc lại hay đổi tên → `Reread`."""
    if (
        t.have_count == t.n_f
        and t.root is not None
        and not t.pending
        and not t.rereading
        and not t.finalizing
    ):
        t.rereading = True
        self._emit(Reread(peer.device_id, t.key.transfer_id, t.file_index, t.leaves))
