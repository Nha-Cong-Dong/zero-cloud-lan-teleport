"""Khôi phục lúc khởi động, xuất bia mộ và tạm dừng lượt trên `TransferEngine`."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING

from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_count
from teleport.core.messages import Cancel, MessageError, Offer, validate_transfer_id
from teleport.core.transfer_types import (
    Direction,
    Outcome,
    RemoveTemp,
    RestoredDone,
    RestoredReceive,
    RestoredSend,
    RestoredTombstone,
    TransferAction,
    TransferKey,
    _block_len,
    _check_age,
    _check_items,
    _check_range,
    _clean_offer_names,
    _copy_bitfield,
    _DoneMemo,
    _manifest_digest,
    _Memo,
    _Phase,
    _Recv,
    _Send,
    _SendFile,
    _Tombstone,
)

if TYPE_CHECKING:
    from teleport.core.transfer import TransferEngine


def export_tombstones(self: TransferEngine, now: float) -> tuple[RestoredTombstone, ...]:
    """Mọi bia mộ còn hạn, cả hai chiều, theo thứ tự ghi (cũ trước), kèm tuổi tính theo `now`.

    Truy vấn thuần: không ghi mốc `now`, không sửa bảng (mục hết TTL bị bỏ qua, không bị xóa).
    `now` sai kiểu hay nhỏ hơn mốc của lời gọi trước → như mọi lời gọi khác.
    """
    now = self._check_now(now)
    found: list[tuple[int, RestoredTombstone]] = []
    for device_id, peer in self._peers.items():
        for direction, transfer_id, memo in peer.memory.tombstones(now):
            age = max(0.0, now - memo.written_at)
            item = RestoredTombstone(device_id, direction, transfer_id, memo.reason, memo.unsent, age)
            found.append((memo.order, item))
    found.sort(key=lambda pair: pair[0])
    return tuple(item for _, item in found)


def restore(
    self: TransferEngine,
    *,
    receives: Sequence[RestoredReceive],
    tombstones: Sequence[RestoredTombstone],
    done: Sequence[RestoredDone],
    now: float,
    sends: Sequence[RestoredSend] = (),
) -> list[TransferAction]:
    """Nạp trạng thái đọc lại từ đĩa; phải là lời gọi đầu tiên (sau lời gọi khác → RuntimeError).

    - Bia mộ và lượt đã xong có tuổi ≥ `REMEMBER_TTL` bị bỏ; phần còn lại vào bảng nhớ theo
      tuổi giảm dần (cùng tuổi: lượt đã xong trước bia mộ, rồi theo thứ tự đưa vào), mỗi mục
      `written_at = now − tuổi`. Bảng mỗi thiết bị vẫn có trần `MAX_REMEMBERED` (bỏ mục cũ).
    - Mỗi lượt nhận thành lượt đang chạy (RUNNING), sở hữu thư mục tạm, chưa có kết nối điều
      khiển: `offline_since = now − tuổi`, khối cao nhất đã ghi = `part_blocks − 1`, không phát
      `OpenPart` (`.part` và `.state` đã có). Kết quả có `Report(StatusChanged(RECONNECTING))`
      của nó; lượt đã `temp_created`, nên `control_up` sau đó gửi `accept` rồi `resume` với
      bitfield khôi phục. Tuổi ≥ `RECONNECT_GRACE` → hết hạn ở `tick` đầu tiên hay ở
      `control_up` đầu tiên của thiết bị đó, cái nào tới trước (Q3). `leaves` là `bytearray`
      thì engine giữ chính nó (app không được dùng lại); kiểu khác thì chép.
    - Lượt nhận trùng khóa một bia mộ được khôi phục (đã hủy mà chưa kịp dọn) không được khôi
      phục: chỉ phát `RemoveTemp` cho thư mục tạm app đã mở cho nó (hợp đồng mục 11).
    - Mỗi lượt gửi khôi phục từ `outbox.json` thành lượt gửi ở trạng thái RECONNECTING với
      `offline_since = now − tuổi`, sẵn sàng gửi lại `offer` (và các `complete` trong `roots`)
      khi có `control_up`, hoặc hết hạn nếu tuổi ≥ `RECONNECT_GRACE`.

    Sai kiểu dãy hay phần tử → TypeError. ValueError khi: `device_id`/`transfer_id` sai hay là
    máy này; một thiết bị có hơn một lượt nhận; `file_index` ≥ số file; `bits` không phải
    `Bitfield` đúng số khối; `leaves` sai độ dài; `part_blocks` ngoài 0…số khối hay có bit
    bật từ `part_blocks` trở đi; tuổi không phải số hữu hạn ≥ 0; `direction`, `reason`,
    `unsent` của bia mộ sai; lượt nhận trùng khóa một lượt đã xong còn hạn; trùng
    `(device_id, transfer_id)` trong `sends`. Không có `TombstonesChanged`: bảng vừa nạp đúng
    bằng thứ đã lưu (trừ mục hết hạn).
    """
    import teleport.core.transfer as _transfer

    if self._last_now is not None:
        raise RuntimeError("restore phải là lời gọi đầu tiên của TransferEngine")
    recvs = _check_items("receives", receives, RestoredReceive)
    stones = _check_items("tombstones", tombstones, RestoredTombstone)
    dones = _check_items("done", done, RestoredDone)
    send_items = _check_items("sends", sends, RestoredSend)
    now = self._check_now(now)
    plans = [self._check_restored_receive(r) for r in recvs]
    if len({r.device_id for r in recvs}) != len(recvs):
        raise ValueError("mỗi thiết bị có tối đa một lượt nhận khôi phục")
    send_plans = [self._check_restored_send(s) for s in send_items]
    seen_send_keys: set[tuple[str, str]] = set()
    for send_rec in send_items:
        pair = (send_rec.device_id, send_rec.offer.transfer_id)
        if pair in seen_send_keys:
            raise ValueError("mỗi lượt gửi khôi phục chỉ xuất hiện một lần")
        seen_send_keys.add(pair)
    memos: list[tuple[float, str, Direction, str, RestoredTombstone | RestoredDone]] = []
    for d in dones:
        self._check_peer_id(d.device_id)
        if not isinstance(d.offer, Offer):
            raise ValueError("offer phải là Offer")
        age = _check_age("age", d.age)
        if age < _transfer.REMEMBER_TTL:
            memos.append((age, d.device_id, Direction.RECEIVE, d.offer.transfer_id, d))
    for s in stones:
        self._check_peer_id(s.device_id)
        if not isinstance(s.direction, Direction):
            raise ValueError("direction phải là Direction")
        try:
            validate_transfer_id(s.transfer_id)
            Cancel(s.transfer_id, s.reason)  # cùng luật `reason` như trên dây
        except MessageError as e:
            raise ValueError(f"bia mộ sai: {e}") from None
        if type(s.unsent) is not bool:
            raise ValueError("unsent phải là bool")
        age = _check_age("age", s.age)
        if age < _transfer.REMEMBER_TTL:
            memos.append((age, s.device_id, s.direction, s.transfer_id, s))
    done_keys = {(m[1], m[3]) for m in memos if isinstance(m[4], RestoredDone)}
    for r in recvs:
        if (r.device_id, r.offer.transfer_id) in done_keys:
            raise ValueError("lượt nhận khôi phục trùng khóa một lượt đã xong")
    self._accept_now(now)
    memos.sort(key=lambda m: -m[0])  # ổn định: cùng tuổi giữ thứ tự đưa vào
    for age, device_id, direction, transfer_id, item in memos:
        memo: _Memo
        if isinstance(item, RestoredDone):
            digest = _manifest_digest(item.offer)
            memo = _DoneMemo(len(item.offer.files), digest, now - age, self._order())
        else:
            memo = _Tombstone(item.reason, item.unsent, now - age, self._order())
        self._peer(device_id).memory.put(direction, transfer_id, memo)
    for r, (n, have_count, have_bytes, age) in zip(recvs, plans, strict=True):
        peer = self._peer(r.device_id)
        transfer_id = r.offer.transfer_id
        if isinstance(peer.memory.get(Direction.RECEIVE, transfer_id, now), _Tombstone):
            self._emit(RemoveTemp(r.device_id, transfer_id))
            continue
        offer = r.offer
        selected = r.selected_indices
        if selected is not None:
            total_size = sum(offer.files[i].size for i in selected)
            verified_bytes = sum(offer.files[i].size for i in selected if i < r.file_index)
        else:
            total_size = sum(entry.size for entry in offer.files)
            verified_bytes = sum(entry.size for entry in offer.files[: r.file_index])
        t = _Recv(
            key=TransferKey(r.device_id, Direction.RECEIVE, transfer_id),
            offer=offer,
            names=_clean_offer_names(offer.files),
            total_size=total_size,
            phase=_Phase.RUNNING,
            owns_temp=True,
            created=True,
            expire_restored=age >= _transfer.RECONNECT_GRACE,
            file_index=r.file_index,
            verified_bytes=verified_bytes,
            n_f=n,
            size_f=offer.files[r.file_index].size,
            bits=_copy_bitfield(r.bits),
            # `bytearray` thì giữ chính nó (app trao quyền sở hữu, không chép file 4 TiB = 128 MiB).
            leaves=r.leaves if isinstance(r.leaves, bytearray) else bytearray(r.leaves),
            have_count=have_count,
            have_bytes=have_bytes,
            hw=r.part_blocks - 1,
            swarm_active=self._swarm_enabled and offer.swarm is not None,
            selected_indices=selected,
        )
        self._add_transfer(peer, t)
        peer.running = t
        peer.offline_since = self._offline_since(now, age)
    for send_rec, (age, roots_map) in zip(send_items, send_plans, strict=True):
        peer = self._peer(send_rec.device_id)
        transfer_id = send_rec.offer.transfer_id
        if (
            isinstance(peer.memory.get(Direction.SEND, transfer_id, now), _Tombstone)
            or (Direction.SEND, transfer_id) in peer.transfers
            or (Direction.RECEIVE, transfer_id) in peer.transfers
        ):
            continue
        offer = send_rec.offer
        t_send = _Send(
            key=TransferKey(send_rec.device_id, Direction.SEND, transfer_id),
            offer=offer,
            names=tuple(entry.rel_path if entry.rel_path else entry.name for entry in offer.files),
            total_size=sum(entry.size for entry in offer.files),
            verified=bytearray(len(offer.files)),
            restored=True,
            expire_restored=age >= _transfer.RECONNECT_GRACE,
        )
        for idx, digest in roots_map.items():
            n_f = block_count(offer.files[idx].size)
            t_send.states[idx] = _SendFile(n_f, Bitfield(n_f), bytearray(), root=digest, seeded=False)
            t_send.served = True
        self._add_transfer(peer, t_send)
        since = self._offline_since(now, age)
        if peer.offline_since is None or since < peer.offline_since:
            peer.offline_since = since
    return self._finish()


def suspend_receiving(self: TransferEngine, now: float) -> list[TransferAction]:
    """Tạm dừng mọi lượt nhận đang chạy (đóng node có trật tự), không hủy.

    Mỗi lượt: `CloseData` các kết nối dữ liệu của nó, `SyncPart` các khối đã ghi mà chưa vào
    lô (để `MARK` của chúng bền), `SuspendTemp`, rồi `TransferEnded(outcome=SUSPENDED)`.
    Không `cancel`, không `RemoveTemp`, không bia mộ, không xét `offer` đang xếp hàng (bên gọi
    hủy chúng sau đó). Từ đó `offer`, `complete`, `cancel` của lượt đó → `[]`, `data_open`
    của nó → chỉ `CloseData`, và `send` không dùng lại được `transfer_id` của nó với thiết bị đó.
    Engine thôi nhận file (`receiving` = False): `offer` mới tới sau đó → `reject{not_receiving}`.
    """
    now = self._check_now(now)
    self._accept_now(now)
    self._receiving = False
    for t in list(self._transfers.values()):
        if isinstance(t, _Recv) and t.phase is _Phase.RUNNING:
            self._suspended.add(t.key)
            self._end(t, Outcome.SUSPENDED, advance=False)
    return self._finish()


def suspend_sends(self: TransferEngine, now: float) -> list[TransferAction]:
    """Tạm dừng mọi lượt gửi (đóng node giữ hàng đợi gửi bền), không gửi `cancel`, không bia mộ.

    Đóng kết nối dữ liệu của lượt gửi và kết thúc với `TransferEnded(outcome=SUSPENDED)`.
    Từ đó mọi message điều khiển hay kết nối dữ liệu tới sau của lượt đó bị bỏ qua và
    không tái sử dụng được `transfer_id` với thiết bị đó. Không thay đổi `receiving`.
    """
    now = self._check_now(now)
    self._accept_now(now)
    for t in list(self._transfers.values()):
        if isinstance(t, _Send):
            self._suspended.add(t.key)
            self._end(t, Outcome.SUSPENDED, advance=False)
    return self._finish()


def _check_restored_receive(self: TransferEngine, r: RestoredReceive) -> tuple[int, int, int, float]:
    """Kiểm một `RestoredReceive`; trả `(số khối, số bit bật, số byte các khối đó, tuổi)`."""
    self._check_peer_id(r.device_id)
    if not isinstance(r.offer, Offer):
        raise ValueError("offer phải là Offer")
    files = r.offer.files
    file_index = r.file_index
    if type(file_index) is not int or not 0 <= file_index < len(files):
        raise ValueError(f"file_index phải là số nguyên 0…{len(files) - 1}")
    size = files[file_index].size
    n = block_count(size)
    if not isinstance(r.bits, Bitfield) or len(r.bits) != n:
        raise ValueError(f"bits phải là Bitfield đúng {n} khối")
    if not isinstance(r.leaves, bytes | bytearray) or len(r.leaves) != DIGEST_SIZE * n:
        raise ValueError(f"leaves phải dài đúng {DIGEST_SIZE * n} byte")
    part_blocks = _check_range("part_blocks", r.part_blocks, n)
    raw = r.bits.to_bytes()
    value = int.from_bytes(raw, "big")
    if value & ((1 << (8 * len(raw) - part_blocks)) - 1):  # bit MSB trước: khối ≥ part_blocks ở đuôi
        raise ValueError("bit của khối từ part_blocks trở đi phải tắt")
    have_count = value.bit_count()
    have_bytes = have_count * BLOCK_SIZE
    if n and n - 1 in r.bits:
        have_bytes -= BLOCK_SIZE - _block_len(size, n - 1)
    return n, have_count, have_bytes, _check_age("age", r.age)


def _check_restored_send(self: TransferEngine, s: RestoredSend) -> tuple[float, dict[int, bytes]]:
    """Kiểm một `RestoredSend`; trả `(tuổi, {file_index: root_bytes})`."""
    self._check_peer_id(s.device_id)
    if not isinstance(s.offer, Offer):
        raise ValueError("offer phải là Offer")
    age = _check_age("age", s.age)
    if not isinstance(s.roots, list | tuple):
        raise TypeError("roots phải là list hoặc tuple")
    n_files = len(s.offer.files)
    roots: dict[int, bytes] = {}
    for item in s.roots:
        if not isinstance(item, list | tuple) or len(item) != 2:
            raise ValueError("mỗi phần tử của roots phải là cặp (file_index, root)")
        idx, digest = item
        if (
            type(idx) is int
            and 0 <= idx < n_files
            and isinstance(digest, bytes)
            and len(digest) == DIGEST_SIZE
        ):
            roots[idx] = digest
    return age, roots


def _offline_since(now: float, age: float) -> float:
    """Mốc mất kết nối của lượt khôi phục: `now − age`; tuổi ≥ `RECONNECT_GRACE` thì chắc chắn
    `mốc + RECONNECT_GRACE ≤ now` (làm tròn số thực không được đẩy hạn sang sau `tick` đầu)."""
    import teleport.core.transfer as _transfer

    grace = _transfer.RECONNECT_GRACE
    since = now - age
    if age >= grace:
        since = min(since, now - grace)
        while since + grace > now:
            since = math.nextafter(since, -math.inf)
    return since
