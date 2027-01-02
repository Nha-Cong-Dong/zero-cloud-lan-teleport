"""Máy trạng thái điều phối Chuyền tay nội bộ (LAN Swarm Relay, sans-IO).

Module không mở socket, không đọc/ghi đĩa và không đọc đồng hồ hệ thống. Tầng `app` đưa
sự kiện mạng/đĩa cùng thời gian monotonic `now` vào `SwarmCoordinator`, rồi thực hiện
danh sách `SwarmAction` trả về theo thứ tự.

Nguyên tắc thiết kế:
- Một cửa sổ trượt hẹp (`SWARM_WINDOW_BLOCKS`) kết hợp đệm RAM dùng chung chặn trần bộ nhớ
  (mvp N3) và luôn phát `FlushBlock` theo thứ tự tăng dần liên tiếp tới máy trạng thái nhận,
  giữ bất biến cấm ghi tạo lỗ (`WriteGapError`).
- Rarest-first trong cửa sổ trượt kèm ưu tiên khẩn cấp cho `disk_cursor` khi có lỗ bị tắc
  (`SWARM_HOLE_URGENT_AFTER`) hoặc peer rớt mạng giữa chừng.
- Nguồn gốc A chỉ phát `SwarmHashes` theo từng lô vừa cửa sổ nhu cầu và chống gửi lặp cùng
  một mảnh cho nhiều peer (`SWARM_SEED_DEDUP_TTL`) trừ khi peer yêu cầu khẩn cấp (`urgent`).
- Ranh giới tin cậy: chỉ máy đã ghép đôi trực tiếp (`peers` đã lọc qua `TrustStore`) mới trao
  đổi `SwarmJoin` / `SwarmHave` / `SwarmPull` / `SwarmDataOpen`.
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
from dataclasses import dataclass, field

from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_count, block_length
from teleport.core.messages import (
    MAX_SWARM_BLOCK_LIST,
    MAX_SWARM_HASH_BATCH,
    FileEntry,
    SwarmHashes,
    SwarmHave,
    SwarmJoin,
    SwarmLeave,
    SwarmPull,
    SwarmPullReject,
    SwarmState,
    validate_device_id,
    validate_transfer_id,
)
from teleport.core.numbers import is_finite

# Hằng số đọc lúc dùng để test chỉnh được qua `monkeypatch`.
SWARM_MIN_TOTAL_BYTES = 16 * 1024 * 1024  # 16 MiB: dưới ngưỡng này gửi thẳng 1-1
SWARM_WINDOW_BLOCKS = 8  # cửa sổ trượt tối đa 8 MiB mỗi file đang nhận
SWARM_HASH_BATCH = 16  # số hash nguồn gốc đọc & phát mỗi lô (<= MAX_SWARM_HASH_BATCH)
SWARM_PULL_BATCH = 4  # số khối tối đa mỗi `SwarmPull`
SWARM_MAX_INFLIGHT_TOTAL = 8  # tối đa 8 khối đang kéo đồng thời trên mỗi file nhận
SWARM_MAX_INFLIGHT_PER_PEER = 4  # tối đa 4 khối đang kéo đồng thời từ một peer
SWARM_PULL_TIMEOUT = 2.5  # giây: quá hạn chưa nhận khối thì định tuyến lại ngay
SWARM_HOLE_URGENT_AFTER = 0.3  # giây: lỗ ở `disk_cursor` chờ quá ngưỡng này được ưu tiên kéo từ A
SWARM_SEED_DEDUP_TTL = 3.0  # giây: nguồn gốc tránh phát lại mảnh đã cấp gần đây trừ khi `urgent`
SWARM_MAX_BAD_STRIKES = 3  # số lần khối sai / vi phạm giao thức từ một peer trước khi loại khỏi nhóm
SWARM_IDLE_DATA_CLOSE = 15.0  # giây: đóng gọn kết nối `SwarmDataOpen` rảnh để tránh `IDLE_TIMEOUT`

SwarmControlMessage = (
    SwarmJoin | SwarmLeave | SwarmHashes | SwarmState | SwarmHave | SwarmPull | SwarmPullReject
)


# ---- Hành động trả về cho tầng `app` ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SendSwarmControl:
    """Gửi `message` lên kết nối điều khiển hiện tại của `device_id`."""

    device_id: str
    message: SwarmControlMessage


@dataclass(frozen=True, slots=True)
class OpenSwarmData:
    """Mở kết nối `SwarmDataOpen` (chỉ bên đang là client của `ControlChannel`)."""

    device_id: str
    origin_id: str
    group_id: str
    puller_id: str
    seq: int


@dataclass(frozen=True, slots=True)
class CloseSwarmData:
    """Đóng kết nối `SwarmDataOpen` theo hướng `(device_id, origin_id, group_id, puller_id)`."""

    device_id: str
    origin_id: str
    group_id: str
    puller_id: str


@dataclass(frozen=True, slots=True)
class PrefetchOrigin:
    """Nguồn gốc A đọc tuần tự + băm `count` khối từ `start_block` vào cache RAM và `MerkleStream`."""

    group_id: str
    file_index: int
    start_block: int
    count: int


@dataclass(frozen=True, slots=True)
class ServeSwarmBlock:
    """Đọc/lấy khối `(file_index, block_index)` (từ RAM cache hoặc đĩa) gửi cho `device_id`."""

    device_id: str
    origin_id: str
    group_id: str
    puller_id: str
    file_index: int
    block_index: int
    seq: int


@dataclass(frozen=True, slots=True)
class FlushSwarmBlock:
    """Đẩy khối đã xác thực **đúng thứ tự liên tiếp** từ RAM staging sang `TransferEngine`."""

    origin_id: str
    group_id: str
    transfer_id: str
    file_index: int
    block_index: int
    digest: bytes


@dataclass(frozen=True, slots=True)
class SwarmOriginFileComplete:
    """Nguồn gốc A đã băm xong toàn bộ `file_index` với `merkle_root`."""

    group_id: str
    file_index: int
    root: bytes


@dataclass(frozen=True, slots=True)
class SendOriginComplete:
    """Gửi `Complete(merkle_root)` tới đúng một peer đã `SwarmJoin` và đang ở đúng `file_index`."""

    device_id: str
    transfer_id: str
    file_index: int
    root: bytes


@dataclass(frozen=True, slots=True)
class OriginPeerProgress:
    """Cập nhật tiến độ đã nhận trên nguồn gốc A cho một `(device_id, transfer_id, file_index)`."""

    device_id: str
    transfer_id: str
    file_index: int
    sent_bytes: int


@dataclass(frozen=True, slots=True)
class SwarmFallbackDirect:
    """Máy nhận không còn khả năng chạy nhóm (hoặc rớt hết peer/hỏng xác thực), quay về 1-1."""

    origin_id: str
    group_id: str
    transfer_id: str


SwarmAction = (
    SendSwarmControl
    | OpenSwarmData
    | CloseSwarmData
    | PrefetchOrigin
    | ServeSwarmBlock
    | FlushSwarmBlock
    | SwarmOriginFileComplete
    | SendOriginComplete
    | OriginPeerProgress
    | SwarmFallbackDirect
)


# ---- Trạng thái nội bộ -----------------------------------------------------------------------


def _check_now(now: float) -> float:
    if isinstance(now, bool) or not isinstance(now, int | float) or not is_finite(now):
        raise ValueError("now phải là số hữu hạn")
    return float(now)


@dataclass(slots=True)
class _PeerControl:
    """Trạng thái kết nối điều khiển hiện tại của một thiết bị tin cậy."""

    device_id: str
    client: bool  # True nếu máy này là client của ControlChannel


@dataclass(slots=True)
class _InFlightPull:
    """Một khối đang được yêu cầu kéo từ `provider_id`."""

    provider_id: str
    seq: int
    requested_at: float
    urgent: bool


@dataclass(slots=True)
class _OriginFile:
    """Trạng thái cấp phát/băm một file tại nguồn gốc A."""

    index: int
    size: int
    n_blocks: int
    hashed_up_to: int = 0
    prefetch_inflight: bool = False
    digests: bytearray = field(default_factory=bytearray)
    root: bytes | None = None
    # block_index -> (peer_id, seeded_at)
    seeded: dict[int, tuple[str, float]] = field(default_factory=dict)
    # peer_id -> mốc block đã gửi SwarmHashes tới đó (đã gửi [0..sent_hashes[p]))
    hashes_sent_to: dict[str, int] = field(default_factory=dict)
    completed_sent_to: set[str] = field(default_factory=set)


@dataclass(slots=True)
class _OriginPeer:
    """Một máy nhận trong nhóm tại nguồn gốc A."""

    device_id: str
    transfer_id: str
    joined: bool = False
    left: bool = False
    file_index: int = 0
    contiguous_end: int = 0
    have_window: set[int] = field(default_factory=set)
    # Hàng chờ mở `SwarmDataOpen` tới peer này (khi peer gửi pull mà A là client hoặc ngược lại)
    pull_seq_seen: int = 0
    data_open: bool = False
    data_seq: int = 0
    last_data_at: float = 0.0
    # Đếm khối đã ghi nhận để tính tiến độ gửi cho A
    acked_blocks: dict[int, set[int]] = field(default_factory=dict)


@dataclass(slots=True)
class _OriginGroup:
    """Phiên điều phối nhóm trên máy gửi gốc A."""

    group_id: str
    files: tuple[FileEntry, ...]
    peers: dict[str, _OriginPeer]
    file_states: list[_OriginFile]
    closed: bool = False


@dataclass(slots=True)
class _RemotePeer:
    """Một peer nhận khác trong nhóm nhìn từ máy nhận B."""

    device_id: str
    joined: bool = False
    left: bool = False
    bad_strikes: int = 0
    banned: bool = False
    # file_index -> contiguous_end (mọi khối < contiguous_end đều có)
    contiguous: dict[int, int] = field(default_factory=dict)
    # file_index -> các khối rời rạc >= contiguous
    extra: dict[int, set[int]] = field(default_factory=dict)
    # file_index -> các khối peer đã báo `unavailable` (kể cả < contiguous)
    unavailable: dict[int, set[int]] = field(default_factory=dict)
    # (file_index, block_index) -> mốc hết backoff sau khi pull bị timeout từ peer này
    pull_backoff: dict[tuple[int, int], float] = field(default_factory=dict)
    # Trạng thái kênh dữ liệu hướng provider -> self (để nhận khối từ peer này)
    recv_data_open: bool = False
    recv_data_seq: int = 0
    recv_last_at: float = 0.0
    # Trạng thái kênh dữ liệu hướng self -> peer (để bơm khối cho peer này)
    send_data_open: bool = False
    send_data_seq: int = 0
    send_last_at: float = 0.0
    pull_seq_seen: int = 0

    def has_block(self, file_index: int, block_index: int) -> bool:
        if block_index in self.unavailable.get(file_index, ()):
            return False
        if block_index < self.contiguous.get(file_index, 0):
            return True
        return block_index in self.extra.get(file_index, ())

    def add_contiguous(self, file_index: int, end: int, extras: Sequence[int]) -> None:
        prev = self.contiguous.get(file_index, 0)
        if end > prev:
            self.contiguous[file_index] = end
        bag = self.extra.setdefault(file_index, set())
        for idx in extras:
            if idx >= self.contiguous.get(file_index, 0):
                bag.add(idx)
        # Dọn các phần tử trong extra đã bị contiguous nuốt
        c_end = self.contiguous.get(file_index, 0)
        if bag:
            bag.difference_update({b for b in bag if b < c_end})

    def add_blocks(self, file_index: int, blocks: Sequence[int]) -> None:
        bag = self.extra.setdefault(file_index, set())
        c_end = self.contiguous.get(file_index, 0)
        for b in blocks:
            if b >= c_end:
                bag.add(b)


@dataclass(slots=True)
class _RecvGroup:
    """Phiên điều phối nhóm tại máy nhận B/C/D."""

    origin_id: str
    group_id: str
    transfer_id: str
    files: tuple[FileEntry, ...]
    peer_order: tuple[str, ...]  # thứ tự toàn nhóm (dùng chia vạch khởi đầu)
    trusted_peers: dict[str, _RemotePeer]  # chỉ các peer có trong TrustStore (trừ chính mình)
    joined: bool = False
    closed: bool = False
    fallback: bool = False
    active_file: int = 0
    n_f: int = 0
    disk_cursor: int = 0  # khối kế tiếp cần FlushSwarmBlock liên tiếp
    flushed: Bitfield = field(default_factory=lambda: Bitfield(0))  # đã FlushSwarmBlock
    staged: dict[int, bytes] = field(default_factory=dict)  # block_index -> digest (đã vào RAM cache)
    known_hashes: dict[int, dict[int, bytes]] = field(default_factory=dict)  # file_index -> {block: digest}
    in_flight: dict[int, _InFlightPull] = field(default_factory=dict)
    origin_backoff: dict[int, float] = field(default_factory=dict)
    cursor_waiting_since: float | None = None
    cursor_urgent_checked: bool = False
    next_pull_seq: int = 1
    # Kênh dữ liệu tới nguồn gốc A (nhận từ A)
    origin_data_open: bool = False
    origin_data_seq: int = 0
    origin_last_at: float = 0.0
    # Bộ đệm gộp `SwarmHave` nhẹ để tránh bắn từng message lẻ liên tục khi có lô khối
    pending_have: dict[int, list[int]] = field(default_factory=dict)
    # Các peer đã gửi SwarmJoin tới ta trước khi ta bấm Nhận
    early_joined_peers: set[str] = field(default_factory=set)
    early_states: dict[str, list[SwarmState]] = field(default_factory=dict)
    early_haves: dict[str, list[SwarmHave]] = field(default_factory=dict)
    early_hashes: list[SwarmHashes] = field(default_factory=list)
    # Khối đã hoàn thành (hoặc có qua delta) ở các file trước để phục vụ peer chậm hơn
    local_contiguous: dict[int, int] = field(default_factory=dict)
    local_extra: dict[int, set[int]] = field(default_factory=dict)


# ---- Bộ điều phối chính ---------------------------------------------------------------------


class SwarmCoordinator:
    """Máy trạng thái thuần điều phối chuyền tay nhiều máy của một node."""

    def __init__(self, own_device_id: str) -> None:
        self._own_id = validate_device_id(own_device_id)
        self._controls: dict[str, _PeerControl] = {}
        self._origins: dict[str, _OriginGroup] = {}
        self._receivers: dict[tuple[str, str], _RecvGroup] = {}
        self._actions: list[SwarmAction] = []
        self._last_now: float = 0.0

    def _emit(self, action: SwarmAction) -> None:
        self._actions.append(action)

    def _drain(self) -> list[SwarmAction]:
        out = self._actions
        self._actions = []
        return out

    # ---- Truy vấn trạng thái -----------------------------------------------------------------

    def is_origin(self, group_id: str) -> bool:
        return group_id in self._origins

    def is_receiver(self, origin_id: str, group_id: str) -> bool:
        return (origin_id, group_id) in self._receivers

    def origin_file_sizes(self, group_id: str) -> tuple[int, ...] | None:
        g = self._origins.get(group_id)
        if g is None:
            return None
        return tuple(f.size for f in g.files)

    def receiver_file_sizes(self, origin_id: str, group_id: str) -> tuple[int, ...] | None:
        g = self._receivers.get((origin_id, group_id))
        if g is None:
            return None
        return tuple(f.size for f in g.files)

    def expected_digest(
        self, origin_id: str, group_id: str, file_index: int, block_index: int
    ) -> bytes | None:
        """Hash SHA-256 gốc do A cấp cho `(origin_id, group_id, file_index, block_index)`."""
        if origin_id == self._own_id:
            og = self._origins.get(group_id)
            if og is None or not 0 <= file_index < len(og.file_states):
                return None
            fs = og.file_states[file_index]
            if block_index >= fs.hashed_up_to:
                return None
            start = block_index * DIGEST_SIZE
            return bytes(fs.digests[start : start + DIGEST_SIZE])
        rg = self._receivers.get((origin_id, group_id))
        if rg is None:
            return None
        fmap = rg.known_hashes.get(file_index)
        if fmap is None:
            return None
        return fmap.get(block_index)

    def receiver_staging_count(self) -> int:
        """Tổng số khối đang giữ ở staging RAM trên mọi lượt nhận nhóm (dùng kiểm tra trần)."""
        return sum(len(rg.staged) for rg in self._receivers.values() if not rg.closed)

    def peer_allows_serve(self, origin_id: str, group_id: str, requester_id: str) -> bool:
        """Kiểm tra máy `requester_id` có thuộc nhóm hợp lệ và được phép kéo khối từ máy này không."""
        if origin_id == self._own_id:
            og = self._origins.get(group_id)
            if og is None or og.closed:
                return False
            op = og.peers.get(requester_id)
            return op is not None and not op.left
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed or not rg.joined:
            return False
        rp = rg.trusted_peers.get(requester_id)
        return rp is not None and not rp.left and not rp.banned

    def peer_allows_receive(self, origin_id: str, group_id: str, provider_id: str) -> bool:
        """Kiểm tra `provider_id` có được phép đẩy khối chuyền tay tới máy nhận này không."""
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed or rg.fallback or not rg.joined:
            return False
        if provider_id == origin_id:
            return True
        rp = rg.trusted_peers.get(provider_id)
        return rp is not None and not rp.left and not rp.banned

    def receiver_active_file(self, origin_id: str, group_id: str) -> int | None:
        rg = self._receivers.get((origin_id, group_id))
        return None if rg is None or rg.closed else rg.active_file

    def receiver_transfer_id(self, origin_id: str, group_id: str) -> str | None:
        rg = self._receivers.get((origin_id, group_id))
        return None if rg is None or rg.closed else rg.transfer_id

    def has_staged_block(self, origin_id: str, group_id: str, file_index: int, block_index: int) -> bool:
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed or file_index != rg.active_file:
            return False
        return block_index in rg.staged

    def receiver_has_block(self, origin_id: str, group_id: str, file_index: int, block_index: int) -> bool:
        """Kiểm tra khối `(file_index, block_index)` đã được flush hoặc stage ở nhóm nhận hay chưa."""
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed:
            return False
        if file_index == rg.active_file:
            return block_index in rg.flushed or block_index in rg.staged
        if file_index < rg.active_file:
            return True
        return block_index < rg.local_contiguous.get(file_index, 0) or block_index in rg.local_extra.get(
            file_index, ()
        )

    def next_wakeup(self) -> float | None:
        """Mốc `now` sớm nhất cần gọi `tick(now)`."""
        earliest: float | None = None
        for rg in self._receivers.values():
            if rg.closed or rg.fallback or not rg.joined:
                continue
            for pull in rg.in_flight.values():
                t = pull.requested_at + SWARM_PULL_TIMEOUT
                if earliest is None or t < earliest:
                    earliest = t
            if (
                rg.cursor_waiting_since is not None
                and not rg.cursor_urgent_checked
                and rg.disk_cursor < rg.n_f
                and rg.disk_cursor not in rg.in_flight
            ):
                t = rg.cursor_waiting_since + SWARM_HOLE_URGENT_AFTER
                if earliest is None or t < earliest:
                    earliest = t
            for until in rg.origin_backoff.values():
                if earliest is None or until < earliest:
                    earliest = until
            if rg.origin_data_open and not any(p.provider_id == rg.origin_id for p in rg.in_flight.values()):
                t = rg.origin_last_at + SWARM_IDLE_DATA_CLOSE
                if earliest is None or t < earliest:
                    earliest = t
            for pid, rp in rg.trusted_peers.items():
                for until in rp.pull_backoff.values():
                    if earliest is None or until < earliest:
                        earliest = until
                if rp.recv_data_open and not any(p.provider_id == pid for p in rg.in_flight.values()):
                    t = rp.recv_last_at + SWARM_IDLE_DATA_CLOSE
                    if earliest is None or t < earliest:
                        earliest = t
                if rp.send_data_open:
                    t = rp.send_last_at + SWARM_IDLE_DATA_CLOSE
                    if earliest is None or t < earliest:
                        earliest = t
        for og in self._origins.values():
            if og.closed:
                continue
            for op in og.peers.values():
                if op.data_open:
                    t = op.last_data_at + SWARM_IDLE_DATA_CLOSE
                    if earliest is None or t < earliest:
                        earliest = t
            for fs in og.file_states:
                for _, seeded_at in fs.seeded.values():
                    t = seeded_at + SWARM_SEED_DEDUP_TTL
                    if earliest is None or t < earliest:
                        earliest = t
        return earliest

    # ---- Vòng đời kết nối điều khiển ---------------------------------------------------------

    def control_up(self, device_id: str, *, client: bool, now: float) -> list[SwarmAction]:
        validate_device_id(device_id)
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        self._controls[device_id] = _PeerControl(device_id, bool(client))
        # Nếu một peer tin cậy trong nhóm vừa kết nối lại, báo SwarmJoin + SwarmState
        for rg in self._receivers.values():
            if rg.closed or rg.fallback or not rg.joined:
                continue
            if device_id == rg.origin_id or device_id in rg.trusted_peers:
                if device_id in rg.trusted_peers:
                    rp = rg.trusted_peers[device_id]
                    if rp.left or rp.banned:
                        continue
                self._emit(SendSwarmControl(device_id, SwarmJoin(rg.origin_id, rg.group_id, rg.transfer_id)))
                self._send_state_to(rg, device_id)
        for rg in self._receivers.values():
            if not rg.closed and not rg.fallback and rg.joined:
                self._schedule_pulls(rg, now)
        return self._drain()

    def control_lost(self, device_id: str, now: float) -> list[SwarmAction]:
        validate_device_id(device_id)
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        self._controls.pop(device_id, None)
        self._handle_peer_disconnect(device_id, now)
        return self._drain()

    def forget_device(self, device_id: str, now: float) -> list[SwarmAction]:
        """Hủy ghép đôi với `device_id`: gỡ ngay khỏi mọi nhóm đang chạy."""
        validate_device_id(device_id)
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        self._controls.pop(device_id, None)
        self._handle_peer_disconnect(device_id, now, permanent=True)
        return self._drain()

    def _handle_peer_disconnect(self, device_id: str, now: float, *, permanent: bool = False) -> None:
        # 1. Ở phía nguồn gốc A
        for og in self._origins.values():
            if og.closed:
                continue
            op = og.peers.get(device_id)
            if op is not None:
                op.joined = False
                if permanent:
                    op.left = True
                if op.data_open:
                    op.data_open = False
                    self._emit(CloseSwarmData(device_id, self._own_id, og.group_id, device_id))
                # Giải phóng ngay các khối chỉ mới seed cho máy vừa rớt để máy khác lấy lại từ A
                for fs in og.file_states:
                    for b in [blk for blk, (pid, _) in fs.seeded.items() if pid == device_id]:
                        del fs.seeded[b]
                    if not permanent and device_id in fs.hashes_sent_to:
                        fs.hashes_sent_to[device_id] = min(fs.hashes_sent_to[device_id], op.contiguous_end)
        # 2. Ở phía máy nhận B/C/D
        for rg in self._receivers.values():
            if rg.closed:
                continue
            if device_id == rg.origin_id:
                if rg.origin_data_open:
                    rg.origin_data_open = False
                    self._emit(CloseSwarmData(device_id, rg.origin_id, rg.group_id, self._own_id))
                self._requeue_pulls_from(rg, device_id, now)
                if permanent:
                    self._close_receiver_group(rg, notify=False, reason="unpaired")
                else:
                    # Vẫn cho phép tiếp tục kéo các khối mà peer B/D đã có!
                    self._schedule_pulls(rg, now)
                continue
            rp = rg.trusted_peers.get(device_id)
            if rp is not None:
                rp.joined = False
                if permanent:
                    rp.left = True
                if rp.recv_data_open:
                    rp.recv_data_open = False
                    self._emit(CloseSwarmData(device_id, rg.origin_id, rg.group_id, self._own_id))
                if rp.send_data_open:
                    rp.send_data_open = False
                    self._emit(CloseSwarmData(device_id, rg.origin_id, rg.group_id, device_id))
                self._requeue_pulls_from(rg, device_id, now)
                self._schedule_pulls(rg, now)

    def _requeue_pulls_from(self, rg: _RecvGroup, provider_id: str, now: float) -> None:
        dropped = [b for b, pull in rg.in_flight.items() if pull.provider_id == provider_id]
        for b in dropped:
            del rg.in_flight[b]
        if dropped and rg.disk_cursor in dropped and rg.cursor_waiting_since is None:
            rg.cursor_waiting_since = now
            rg.cursor_urgent_checked = False

    # ---- Khởi tạo & kết thúc nhóm ------------------------------------------------------------

    def start_origin(
        self,
        group_id: str,
        files: Sequence[FileEntry],
        targets: Sequence[tuple[str, str]],
        now: float,
    ) -> list[SwarmAction]:
        """Khởi tạo phiên nhóm tại nguồn gốc A cho danh sách `(device_id, transfer_id)`."""
        validate_transfer_id(group_id)
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        if group_id in self._origins:
            raise ValueError(f"group_id {group_id} đã tồn tại")
        peers: dict[str, _OriginPeer] = {}
        for did, tid in targets:
            validate_device_id(did)
            validate_transfer_id(tid)
            if did == self._own_id:
                raise ValueError("không gửi tới chính mình")
            peers[did] = _OriginPeer(device_id=did, transfer_id=tid)
        file_states = [
            _OriginFile(index=i, size=entry.size, n_blocks=block_count(entry.size))
            for i, entry in enumerate(files)
        ]
        self._origins[group_id] = _OriginGroup(
            group_id=group_id,
            files=tuple(files),
            peers=peers,
            file_states=file_states,
        )
        return self._drain()

    def register_receiver(
        self,
        origin_id: str,
        group_id: str,
        transfer_id: str,
        files: Sequence[FileEntry],
        peers: Sequence[str],
        trusted_peer_ids: Sequence[str],
        now: float,
    ) -> list[SwarmAction]:
        """Đăng ký `Offer.swarm` khi nhận `Offer` (chưa bấm Nhận; chờ `join_receiver`)."""
        validate_device_id(origin_id)
        validate_transfer_id(group_id)
        validate_transfer_id(transfer_id)
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        key = (origin_id, group_id)
        existing = self._receivers.get(key)
        if existing is not None:
            return self._drain()
        trusted_set = set(trusted_peer_ids)
        peer_map: dict[str, _RemotePeer] = {}
        for pid in peers:
            validate_device_id(pid)
            if pid != self._own_id and pid != origin_id and pid in trusted_set:
                peer_map[pid] = _RemotePeer(device_id=pid)
        rg = _RecvGroup(
            origin_id=origin_id,
            group_id=group_id,
            transfer_id=transfer_id,
            files=tuple(files),
            peer_order=tuple(sorted(peers)),
            trusted_peers=peer_map,
        )
        self._receivers[key] = rg
        return self._drain()

    def join_receiver(
        self,
        origin_id: str,
        group_id: str,
        now: float,
        *,
        file_index: int = 0,
        have_bits: Bitfield | None = None,
    ) -> list[SwarmAction]:
        """Máy nhận đã `temp_created` (chấp nhận lượt): tham gia băng chuyền nhóm."""
        validate_device_id(origin_id)
        validate_transfer_id(group_id)
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed or rg.fallback:
            return self._drain()
        rg.joined = True
        self._init_receiver_file(rg, file_index, have_bits, now)
        # Gửi SwarmJoin + SwarmState tới nguồn gốc A và mọi peer tin cậy đang kết nối
        if rg.origin_id in self._controls:
            self._emit(SendSwarmControl(rg.origin_id, SwarmJoin(rg.origin_id, rg.group_id, rg.transfer_id)))
            self._send_state_to(rg, rg.origin_id)
        for pid, rp in rg.trusted_peers.items():
            if pid in self._controls and not rp.left and not rp.banned:
                self._emit(SendSwarmControl(pid, SwarmJoin(rg.origin_id, rg.group_id, rg.transfer_id)))
                self._send_state_to(rg, pid)
        # Áp các message tới sớm trước khi người dùng bấm Nhận
        for pid in list(rg.early_joined_peers):
            if pid in rg.trusted_peers:
                rg.trusted_peers[pid].joined = True
        rg.early_joined_peers.clear()
        for sh in rg.early_hashes:
            self._apply_hashes(rg, sh)
        rg.early_hashes.clear()
        for pid, states in rg.early_states.items():
            peer_st = rg.trusted_peers.get(pid)
            if peer_st is not None:
                for st in states:
                    peer_st.add_contiguous(st.file_index, st.contiguous_end, st.extra_blocks)
        rg.early_states.clear()
        for pid, haves in rg.early_haves.items():
            peer_hv = rg.trusted_peers.get(pid)
            if peer_hv is not None:
                for hv in haves:
                    peer_hv.add_blocks(hv.file_index, hv.blocks)
        rg.early_haves.clear()
        self._schedule_pulls(rg, now)
        return self._drain()

    def receiver_start_file(
        self,
        origin_id: str,
        group_id: str,
        file_index: int,
        have_bits: Bitfield | None,
        now: float,
    ) -> list[SwarmAction]:
        """Chuyển sang nhận `file_index` kế tiếp (sau `Verified` file trước hoặc sau `delta_done`)."""
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed or rg.fallback or not rg.joined:
            return self._drain()
        # Đánh dấu file trước đã xong đủ khối để phục vụ peer chậm nếu cần
        if file_index > 0 and file_index - 1 < len(rg.files):
            prev_n = block_count(rg.files[file_index - 1].size)
            rg.local_contiguous[file_index - 1] = prev_n
            rg.local_extra.pop(file_index - 1, None)
        self._init_receiver_file(rg, file_index, have_bits, now)
        if rg.origin_id in self._controls:
            self._send_state_to(rg, rg.origin_id)
        for pid, rp in rg.trusted_peers.items():
            if rp.joined and not rp.left and not rp.banned and pid in self._controls:
                self._send_state_to(rg, pid)
        self._schedule_pulls(rg, now)
        return self._drain()

    def _init_receiver_file(
        self,
        rg: _RecvGroup,
        file_index: int,
        have_bits: Bitfield | None,
        now: float,
    ) -> None:
        rg.active_file = file_index
        rg.staged.clear()
        rg.in_flight.clear()
        rg.cursor_waiting_since = None
        rg.cursor_urgent_checked = False
        if file_index >= len(rg.files):
            rg.n_f = 0
            rg.disk_cursor = 0
            rg.flushed = Bitfield(0)
            return
        n_f = block_count(rg.files[file_index].size)
        rg.n_f = n_f
        if have_bits is not None and len(have_bits) == n_f:
            rg.flushed = Bitfield.from_base64(have_bits.to_base64(), n_f)
        else:
            rg.flushed = Bitfield(n_f)
        # Tìm lỗ đầu tiên chưa có trên đĩa
        cursor = 0
        while cursor < n_f and cursor in rg.flushed:
            cursor += 1
        rg.disk_cursor = cursor
        rg.local_contiguous[file_index] = cursor
        extras: set[int] = set()
        for idx in range(cursor, n_f):
            if idx in rg.flushed:
                extras.add(idx)
        rg.local_extra[file_index] = extras
        if cursor < n_f:
            rg.cursor_waiting_since = now
            rg.cursor_urgent_checked = False

    def _send_state_to(self, rg: _RecvGroup, target_id: str) -> None:
        if rg.active_file >= len(rg.files):
            return
        c_end = rg.local_contiguous.get(rg.active_file, rg.disk_cursor)
        extras = sorted(
            b for b in (rg.local_extra.get(rg.active_file, set()) | set(rg.staged.keys())) if b >= c_end
        )[:MAX_SWARM_BLOCK_LIST]
        self._emit(
            SendSwarmControl(
                target_id,
                SwarmState(rg.origin_id, rg.group_id, rg.active_file, c_end, tuple(extras)),
            )
        )

    def end_origin_peer(self, group_id: str, device_id: str, reason: str, now: float) -> list[SwarmAction]:
        """Một máy nhận trên A đã xong (`DONE`), từ chối (`REJECTED`) hoặc hủy (`CANCELLED`)."""
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        og = self._origins.get(group_id)
        if og is None or og.closed:
            return self._drain()
        op = og.peers.get(device_id)
        if op is not None:
            op.joined = False
            op.left = True
            if op.data_open:
                op.data_open = False
                self._emit(CloseSwarmData(device_id, self._own_id, group_id, device_id))
            if device_id in self._controls:
                self._emit(SendSwarmControl(device_id, SwarmLeave(self._own_id, group_id, reason)))
        if all(p.left for p in og.peers.values()):
            og.closed = True
            self._origins.pop(group_id, None)
        return self._drain()

    def close_origin(self, group_id: str, reason: str, now: float) -> list[SwarmAction]:
        """Đóng toàn bộ nhóm tại nguồn gốc A (hủy, đóng app, lỗi nguồn)."""
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        og = self._origins.pop(group_id, None)
        if og is None or og.closed:
            return self._drain()
        og.closed = True
        for pid, op in og.peers.items():
            if op.data_open:
                op.data_open = False
                self._emit(CloseSwarmData(pid, self._own_id, group_id, pid))
            if not op.left and pid in self._controls:
                self._emit(SendSwarmControl(pid, SwarmLeave(self._own_id, group_id, reason)))
        return self._drain()

    def close_receiver(
        self,
        origin_id: str,
        group_id: str,
        reason: str,
        now: float,
        *,
        notify: bool = True,
    ) -> list[SwarmAction]:
        """Đóng nhóm ở phía máy nhận (xong toàn lượt, từ chối, hủy, tạm dừng)."""
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        rg = self._receivers.get((origin_id, group_id))
        if rg is None:
            return self._drain()
        self._close_receiver_group(rg, notify=notify, reason=reason)
        return self._drain()

    def _close_receiver_group(self, rg: _RecvGroup, *, notify: bool, reason: str) -> None:
        if rg.closed:
            return
        rg.closed = True
        self._receivers.pop((rg.origin_id, rg.group_id), None)
        if rg.origin_data_open:
            rg.origin_data_open = False
            self._emit(CloseSwarmData(rg.origin_id, rg.origin_id, rg.group_id, self._own_id))
        if notify and rg.origin_id in self._controls:
            self._emit(SendSwarmControl(rg.origin_id, SwarmLeave(rg.origin_id, rg.group_id, reason)))
        for pid, rp in rg.trusted_peers.items():
            if rp.recv_data_open:
                rp.recv_data_open = False
                self._emit(CloseSwarmData(pid, rg.origin_id, rg.group_id, self._own_id))
            if rp.send_data_open:
                rp.send_data_open = False
                self._emit(CloseSwarmData(pid, rg.origin_id, rg.group_id, pid))
            if notify and not rp.left and pid in self._controls:
                self._emit(SendSwarmControl(pid, SwarmLeave(rg.origin_id, rg.group_id, reason)))

    # ---- Nguồn gốc A: đọc trước, phát `SwarmHashes`, cấp phát khối ----------------------------

    def origin_prefetched(
        self,
        group_id: str,
        file_index: int,
        start_block: int,
        digests: bytes,
        root: bytes | None,
        now: float,
    ) -> list[SwarmAction]:
        """A đã đọc + băm xong lô khối `[start_block .. start_block + count)` vào cache RAM."""
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        og = self._origins.get(group_id)
        if og is None or og.closed or not 0 <= file_index < len(og.file_states):
            return self._drain()
        fs = og.file_states[file_index]
        fs.prefetch_inflight = False
        if start_block != fs.hashed_up_to:
            return self._drain()
        if len(digests) % DIGEST_SIZE != 0 or not digests:
            raise ValueError("digests phải là bội số dương của DIGEST_SIZE")
        count = len(digests) // DIGEST_SIZE
        fs.digests.extend(digests)
        fs.hashed_up_to += count
        # Phát lô hash mới tới mọi peer đang ở (hoặc gần) file này
        self._push_hashes_to_peers(og, fs)
        if fs.hashed_up_to == fs.n_blocks and root is not None:
            fs.root = root
            self._emit(SwarmOriginFileComplete(group_id, file_index, root))
            for pid, op in og.peers.items():
                self._maybe_send_complete_to(og, fs, pid, op)
        self._maybe_prefetch_origin(og, fs)
        return self._drain()

    def _maybe_send_complete_to(self, og: _OriginGroup, fs: _OriginFile, pid: str, op: _OriginPeer) -> None:
        if (
            fs.root is not None
            and op.joined
            and not op.left
            and op.file_index == fs.index
            and pid not in fs.completed_sent_to
        ):
            fs.completed_sent_to.add(pid)
            self._emit(SendOriginComplete(pid, op.transfer_id, fs.index, fs.root))

    def _emit_origin_progress(self, fs: _OriginFile, op: _OriginPeer) -> None:
        if fs.n_blocks == 0 or op.file_index != fs.index:
            return
        acked = op.acked_blocks.get(fs.index, set())
        extras = {b for b in acked if b >= op.contiguous_end}
        total_blocks = op.contiguous_end + len(extras)
        sent_bytes = total_blocks * BLOCK_SIZE
        last = fs.n_blocks - 1
        if last < op.contiguous_end or last in extras:
            sent_bytes -= BLOCK_SIZE - block_length(fs.size, last)
        sent_bytes = min(fs.size, max(0, sent_bytes))
        self._emit(OriginPeerProgress(op.device_id, op.transfer_id, fs.index, sent_bytes))

    def _maybe_prefetch_origin(self, og: _OriginGroup, fs: _OriginFile) -> None:
        if og.closed or fs.prefetch_inflight or fs.hashed_up_to >= fs.n_blocks:
            return
        max_frontier = 0
        has_peer_on_file = False
        for op in og.peers.values():
            if op.left or not op.joined:
                continue
            if op.file_index == fs.index:
                has_peer_on_file = True
                max_frontier = max(max_frontier, op.contiguous_end)
            elif op.file_index > fs.index:
                has_peer_on_file = True
                max_frontier = fs.n_blocks
        if not has_peer_on_file:
            return
        target = min(fs.n_blocks, max_frontier + SWARM_HASH_BATCH)
        if fs.hashed_up_to < target:
            count = min(SWARM_HASH_BATCH, fs.n_blocks - fs.hashed_up_to)
            fs.prefetch_inflight = True
            self._emit(PrefetchOrigin(og.group_id, fs.index, fs.hashed_up_to, count))

    def _push_hashes_to_peers(self, og: _OriginGroup, fs: _OriginFile) -> None:
        if fs.hashed_up_to == 0:
            return
        for pid, op in og.peers.items():
            if op.left or not op.joined or pid not in self._controls:
                continue
            if op.file_index != fs.index:
                continue
            sent = fs.hashes_sent_to.get(pid, 0)
            limit = min(fs.hashed_up_to, op.contiguous_end + SWARM_HASH_BATCH * 2)
            while sent < limit:
                end = min(limit, sent + MAX_SWARM_HASH_BATCH)
                chunk = bytes(fs.digests[sent * DIGEST_SIZE : end * DIGEST_SIZE])
                b64 = base64.b64encode(chunk).decode("ascii")
                self._emit(
                    SendSwarmControl(
                        pid,
                        SwarmHashes(og.group_id, op.transfer_id, fs.index, sent, b64),
                    )
                )
                sent = end
            fs.hashes_sent_to[pid] = sent

    # ---- Xử lý message điều khiển đến --------------------------------------------------------

    def on_message(self, device_id: str, msg: SwarmControlMessage, now: float) -> list[SwarmAction]:
        """Xử lý message swarm đến từ `device_id` (đã xác thực mTLS trên ControlChannel)."""
        validate_device_id(device_id)
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        if isinstance(msg, SwarmJoin):
            self._on_join(device_id, msg, now)
        elif isinstance(msg, SwarmLeave):
            self._on_leave(device_id, msg, now)
        elif isinstance(msg, SwarmHashes):
            self._on_hashes(device_id, msg, now)
        elif isinstance(msg, SwarmState):
            self._on_state(device_id, msg, now)
        elif isinstance(msg, SwarmHave):
            self._on_have(device_id, msg, now)
        elif isinstance(msg, SwarmPull):
            self._on_pull(device_id, msg, now)
        elif isinstance(msg, SwarmPullReject):
            self._on_pull_reject(device_id, msg, now)
        return self._drain()

    def _on_join(self, device_id: str, msg: SwarmJoin, now: float) -> None:
        if msg.origin_id == self._own_id:
            og = self._origins.get(msg.group_id)
            if og is None or og.closed:
                return
            op = og.peers.get(device_id)
            if op is None or op.left or op.transfer_id != msg.transfer_id:
                return
            op.joined = True
            if op.file_index < len(og.file_states):
                fs = og.file_states[op.file_index]
                self._maybe_prefetch_origin(og, fs)
                self._push_hashes_to_peers(og, fs)
                self._maybe_send_complete_to(og, fs, device_id, op)
            return
        rg = self._receivers.get((msg.origin_id, msg.group_id))
        if rg is None or rg.closed:
            return
        rp = rg.trusted_peers.get(device_id)
        if rp is None or rp.left or rp.banned:
            return
        if not rg.joined:
            rg.early_joined_peers.add(device_id)
            return
        already_joined = rp.joined
        rp.joined = True
        if not already_joined and device_id in self._controls:
            self._emit(SendSwarmControl(device_id, SwarmJoin(rg.origin_id, rg.group_id, rg.transfer_id)))
            self._send_state_to(rg, device_id)
        self._schedule_pulls(rg, now)

    def _on_leave(self, device_id: str, msg: SwarmLeave, now: float) -> None:
        if msg.origin_id == self._own_id:
            og = self._origins.get(msg.group_id)
            if og is None or og.closed:
                return
            op = og.peers.get(device_id)
            if op is None:
                return
            op.joined = False
            op.left = True
            if op.data_open:
                op.data_open = False
                self._emit(CloseSwarmData(device_id, self._own_id, og.group_id, device_id))
            for fs in og.file_states:
                for b in [blk for blk, (pid, _) in fs.seeded.items() if pid == device_id]:
                    del fs.seeded[b]
            return
        rg = self._receivers.get((msg.origin_id, msg.group_id))
        if rg is None or rg.closed:
            return
        if device_id == rg.origin_id:
            if msg.reason in ("user", "source_changed", "error", "expired", "cancelled"):
                self._close_receiver_group(rg, notify=False, reason=msg.reason)
                return
            # A tạm dừng (`suspended` / `closed`): vẫn giữ nhóm cho phần peer đang giữ
            if rg.origin_data_open:
                rg.origin_data_open = False
                self._emit(CloseSwarmData(device_id, rg.origin_id, rg.group_id, self._own_id))
            self._requeue_pulls_from(rg, device_id, now)
            self._schedule_pulls(rg, now)
            return
        rp = rg.trusted_peers.get(device_id)
        if rp is not None:
            rp.joined = False
            rp.left = True
            if rp.recv_data_open:
                rp.recv_data_open = False
                self._emit(CloseSwarmData(device_id, rg.origin_id, rg.group_id, self._own_id))
            if rp.send_data_open:
                rp.send_data_open = False
                self._emit(CloseSwarmData(device_id, rg.origin_id, rg.group_id, device_id))
            self._requeue_pulls_from(rg, device_id, now)
            self._schedule_pulls(rg, now)

    def _on_hashes(self, device_id: str, msg: SwarmHashes, now: float) -> None:
        # Chỉ nhận `SwarmHashes` trực tiếp từ đúng nguồn gốc `origin_id` của phiên!
        rg = self._receivers.get((device_id, msg.group_id))
        if rg is None or rg.closed or rg.transfer_id != msg.transfer_id:
            return
        if msg.file_index >= len(rg.files):
            return
        if not rg.joined:
            if len(rg.early_hashes) < 64:
                rg.early_hashes.append(msg)
            return
        self._apply_hashes(rg, msg)
        self._schedule_pulls(rg, now)

    def _apply_hashes(self, rg: _RecvGroup, msg: SwarmHashes) -> None:
        if msg.file_index >= len(rg.files):
            return
        n = block_count(rg.files[msg.file_index].size)
        raw = base64.b64decode(msg.hashes.encode("ascii"), validate=True)
        count = len(raw) // DIGEST_SIZE
        fmap = rg.known_hashes.setdefault(msg.file_index, {})
        # Chặn bảng hash quá lớn trong RAM bằng cách chỉ giữ phần từ vùng chưa flush hoặc vừa gần đây
        floor = 0 if msg.file_index != rg.active_file else max(0, rg.disk_cursor - SWARM_HASH_BATCH)
        for i in range(count):
            idx = msg.start_block + i
            if idx >= n or idx < floor:
                continue
            fmap[idx] = raw[i * DIGEST_SIZE : (i + 1) * DIGEST_SIZE]

    def _on_state(self, device_id: str, msg: SwarmState, now: float) -> None:
        if msg.origin_id == self._own_id:
            og = self._origins.get(msg.group_id)
            if og is None or og.closed or msg.file_index >= len(og.files):
                return
            op = og.peers.get(device_id)
            if op is None or op.left:
                return
            op.joined = True
            op.file_index = msg.file_index
            fs = og.file_states[msg.file_index]
            n = fs.n_blocks
            op.contiguous_end = min(msg.contiguous_end, n)
            op.have_window = {b for b in msg.extra_blocks if b < n}
            acked = op.acked_blocks.setdefault(msg.file_index, set())
            acked.update(op.have_window)
            acked.difference_update({b for b in acked if b < op.contiguous_end})
            while op.contiguous_end in acked:
                acked.discard(op.contiguous_end)
                op.contiguous_end += 1
            self._emit_origin_progress(fs, op)
            self._maybe_prefetch_origin(og, fs)
            self._push_hashes_to_peers(og, fs)
            self._maybe_send_complete_to(og, fs, device_id, op)
            return
        rg = self._receivers.get((msg.origin_id, msg.group_id))
        if rg is None or rg.closed or msg.file_index >= len(rg.files):
            return
        rp = rg.trusted_peers.get(device_id)
        if rp is None or rp.left or rp.banned:
            return
        if not rg.joined:
            q = rg.early_states.setdefault(device_id, [])
            if len(q) < 16:
                q.append(msg)
            return
        rp.joined = True
        n = block_count(rg.files[msg.file_index].size)
        c_end = min(msg.contiguous_end, n)
        extras = [b for b in msg.extra_blocks if b < n]
        rp.add_contiguous(msg.file_index, c_end, extras)
        self._schedule_pulls(rg, now)

    def _on_have(self, device_id: str, msg: SwarmHave, now: float) -> None:
        if msg.origin_id == self._own_id:
            og = self._origins.get(msg.group_id)
            if og is None or og.closed or msg.file_index >= len(og.files):
                return
            op = og.peers.get(device_id)
            if op is None or op.left:
                return
            n = block_count(og.files[msg.file_index].size)
            fs = og.file_states[msg.file_index]
            acked = op.acked_blocks.setdefault(msg.file_index, set())
            for b in msg.blocks:
                if b < n:
                    acked.add(b)
                    # Khối đã được ít nhất 1 peer xác thực giữ -> dọn khỏi `seeded` để không chặn lại
                    seeded = fs.seeded.get(b)
                    if seeded is not None and seeded[0] == device_id:
                        del fs.seeded[b]
            if msg.file_index == op.file_index:
                while op.contiguous_end in acked:
                    acked.discard(op.contiguous_end)
                    op.contiguous_end += 1
                self._emit_origin_progress(fs, op)
                self._maybe_prefetch_origin(og, fs)
                self._push_hashes_to_peers(og, fs)
                self._maybe_send_complete_to(og, fs, device_id, op)
            return
        rg = self._receivers.get((msg.origin_id, msg.group_id))
        if rg is None or rg.closed or msg.file_index >= len(rg.files):
            return
        rp = rg.trusted_peers.get(device_id)
        if rp is None or rp.left or rp.banned:
            return
        if not rg.joined:
            q = rg.early_haves.setdefault(device_id, [])
            if len(q) < 64:
                q.append(msg)
            return
        n = block_count(rg.files[msg.file_index].size)
        rp.joined = True
        rp.add_blocks(msg.file_index, [b for b in msg.blocks if b < n])
        self._schedule_pulls(rg, now)

    def _on_pull(self, device_id: str, msg: SwarmPull, now: float) -> None:
        if msg.origin_id == self._own_id:
            self._on_origin_pull(device_id, msg, now)
            return
        rg = self._receivers.get((msg.origin_id, msg.group_id))
        if rg is None or rg.closed or not rg.joined or msg.file_index >= len(rg.files):
            self._emit(
                SendSwarmControl(
                    device_id,
                    SwarmPullReject(
                        msg.origin_id, msg.group_id, msg.file_index, msg.seq, msg.blocks, "unavailable"
                    ),
                )
            )
            return
        rp = rg.trusted_peers.get(device_id)
        if rp is None or rp.left or rp.banned:
            return
        if msg.seq <= rp.pull_seq_seen:
            return
        rp.pull_seq_seen = msg.seq
        n = block_count(rg.files[msg.file_index].size)
        serve_list: list[int] = []
        reject_list: list[int] = []
        for b in msg.blocks:
            if b >= n:
                continue
            if self._local_has_block(rg, msg.file_index, b):
                serve_list.append(b)
            else:
                reject_list.append(b)
        if reject_list:
            self._emit(
                SendSwarmControl(
                    device_id,
                    SwarmPullReject(
                        msg.origin_id,
                        msg.group_id,
                        msg.file_index,
                        msg.seq,
                        tuple(reject_list),
                        "unavailable",
                    ),
                )
            )
        if not serve_list:
            return
        self._ensure_open_send_data(device_id, rg.origin_id, rg.group_id, device_id, rp, now)
        for b in serve_list:
            self._emit(
                ServeSwarmBlock(device_id, rg.origin_id, rg.group_id, device_id, msg.file_index, b, msg.seq)
            )

    def _on_origin_pull(self, device_id: str, msg: SwarmPull, now: float) -> None:
        og = self._origins.get(msg.group_id)
        if og is None or og.closed or msg.file_index >= len(og.files):
            return
        op = og.peers.get(device_id)
        if op is None or op.left:
            return
        if msg.seq <= op.pull_seq_seen:
            return
        op.pull_seq_seen = msg.seq
        op.joined = True
        fs = og.file_states[msg.file_index]
        # Nếu peer đang kéo từ file khác tiến độ trước, đẩy prefetch/hash ngay
        if msg.file_index == op.file_index:
            op.contiguous_end = max(op.contiguous_end, min(msg.blocks))
        self._maybe_prefetch_origin(og, fs)
        serve_list: list[int] = []
        reject_list: list[int] = []
        for b in msg.blocks:
            if b >= fs.n_blocks:
                continue
            seeded = fs.seeded.get(b)
            # Kiểm chống gửi lặp mảnh: nếu mảnh vừa cấp cho peer khác còn sống trong hạn TTL
            # và lần kéo này không khẩn cấp (`urgent=False`), từ chối nhẹ để peer kéo từ nhóm.
            if (
                not msg.urgent
                and seeded is not None
                and seeded[0] != device_id
                and (now - seeded[1]) < SWARM_SEED_DEDUP_TTL
                and (seeded_peer := og.peers.get(seeded[0])) is not None
                and not seeded_peer.left
                and seeded_peer.joined
            ):
                reject_list.append(b)
                continue
            fs.seeded[b] = (device_id, now)
            serve_list.append(b)
        if reject_list:
            self._emit(
                SendSwarmControl(
                    device_id,
                    SwarmPullReject(
                        self._own_id,
                        og.group_id,
                        msg.file_index,
                        msg.seq,
                        tuple(reject_list),
                        "already_seeded",
                    ),
                )
            )
        if not serve_list:
            return
        ctl = self._controls.get(device_id)
        if ctl is not None and ctl.client and not op.data_open:
            op.data_open = True
            op.data_seq += 1
            op.last_data_at = now
            self._emit(OpenSwarmData(device_id, self._own_id, og.group_id, device_id, op.data_seq))
        op.last_data_at = now
        for b in serve_list:
            self._emit(
                ServeSwarmBlock(device_id, self._own_id, og.group_id, device_id, msg.file_index, b, msg.seq)
            )

    def _ensure_open_send_data(
        self,
        peer_id: str,
        origin_id: str,
        group_id: str,
        puller_id: str,
        rp: _RemotePeer,
        now: float,
    ) -> None:
        ctl = self._controls.get(peer_id)
        if ctl is not None and ctl.client and not rp.send_data_open:
            rp.send_data_open = True
            rp.send_data_seq += 1
            rp.send_last_at = now
            self._emit(OpenSwarmData(peer_id, origin_id, group_id, puller_id, rp.send_data_seq))
        rp.send_last_at = now

    def _on_pull_reject(self, device_id: str, msg: SwarmPullReject, now: float) -> None:
        rg = self._receivers.get((msg.origin_id, msg.group_id))
        if rg is None or rg.closed or not rg.joined or msg.file_index != rg.active_file:
            return
        changed = False
        for b in msg.blocks:
            inflight = rg.in_flight.get(b)
            if inflight is not None and inflight.provider_id == device_id and inflight.seq == msg.seq:
                del rg.in_flight[b]
                changed = True
                if b == rg.disk_cursor and rg.cursor_waiting_since is None:
                    rg.cursor_waiting_since = now
                    rg.cursor_urgent_checked = False
        if msg.reason == "already_seeded":
            until = now + SWARM_HOLE_URGENT_AFTER
            for b in msg.blocks:
                rg.origin_backoff[b] = until
        elif msg.reason == "unavailable" and device_id in rg.trusted_peers:
            # Peer không còn khối này (ví dụ bị routing_rules dời đi): loại khỏi quảng cáo của peer
            rp = rg.trusted_peers[device_id]
            rp.unavailable.setdefault(msg.file_index, set()).update(msg.blocks)
            extra = rp.extra.get(msg.file_index)
            if extra is not None:
                extra.difference_update(msg.blocks)
        if changed:
            self._schedule_pulls(rg, now)

    def _local_has_block(self, rg: _RecvGroup, file_index: int, block_index: int) -> bool:
        if file_index == rg.active_file and (block_index in rg.flushed or block_index in rg.staged):
            return True
        if block_index < rg.local_contiguous.get(file_index, 0):
            return True
        return block_index in rg.local_extra.get(file_index, ())

    # ---- Kết nối dữ liệu & nhận khối ---------------------------------------------------------

    def data_opened(
        self,
        peer_id: str,
        origin_id: str,
        group_id: str,
        puller_id: str,
        seq: int,
        now: float,
    ) -> None:
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        if origin_id == self._own_id:
            og = self._origins.get(group_id)
            if og is not None and (op := og.peers.get(peer_id)) is not None:
                op.data_open = True
                op.data_seq = max(op.data_seq, seq)
                op.last_data_at = now
            return
        rg = self._receivers.get((origin_id, group_id))
        if rg is None:
            return
        if peer_id == origin_id and puller_id == self._own_id:
            rg.origin_data_open = True
            rg.origin_data_seq = max(rg.origin_data_seq, seq)
            rg.origin_last_at = now
            return
        rp = rg.trusted_peers.get(peer_id)
        if rp is None:
            return
        if puller_id == self._own_id:
            rp.recv_data_open = True
            rp.recv_data_seq = max(rp.recv_data_seq, seq)
            rp.recv_last_at = now
        elif puller_id == peer_id:
            rp.send_data_open = True
            rp.send_data_seq = max(rp.send_data_seq, seq)
            rp.send_last_at = now

    def data_closed(
        self,
        peer_id: str,
        origin_id: str,
        group_id: str,
        puller_id: str,
        now: float,
    ) -> list[SwarmAction]:
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        if origin_id == self._own_id:
            og = self._origins.get(group_id)
            if og is not None and (op := og.peers.get(peer_id)) is not None:
                op.data_open = False
            return self._drain()
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed:
            return self._drain()
        if peer_id == origin_id and puller_id == self._own_id:
            rg.origin_data_open = False
            self._requeue_pulls_from(rg, peer_id, now)
            self._schedule_pulls(rg, now)
        elif (rp := rg.trusted_peers.get(peer_id)) is not None:
            if puller_id == self._own_id:
                rp.recv_data_open = False
                self._requeue_pulls_from(rg, peer_id, now)
                self._schedule_pulls(rg, now)
            elif puller_id == peer_id:
                rp.send_data_open = False
        return self._drain()

    def block_received(
        self,
        from_peer_id: str,
        origin_id: str,
        group_id: str,
        file_index: int,
        block_index: int,
        digest: bytes,
        now: float,
    ) -> list[SwarmAction]:
        """Khối `(file_index, block_index)` đã được kiểm khớp hash gốc từ A."""
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed or not rg.joined or file_index != rg.active_file:
            return self._drain()
        if not 0 <= block_index < rg.n_f:
            return self._drain()
        if from_peer_id == origin_id:
            rg.origin_last_at = now
        elif (rp := rg.trusted_peers.get(from_peer_id)) is not None:
            rp.recv_last_at = now
        # Xóa khỏi in-flight
        rg.in_flight.pop(block_index, None)
        if block_index in rg.flushed or block_index in rg.staged:
            return self._drain()
        rg.staged[block_index] = digest
        rg.local_extra.setdefault(file_index, set()).add(block_index)
        # Báo ngay SwarmHave cho A và mọi peer tin cậy đang tham gia
        self._broadcast_have(rg, file_index, (block_index,))
        # Xả tuần tự mọi khối liên tiếp từ `disk_cursor` để giữ bất biến cấm ghi tạo lỗ
        while rg.disk_cursor < rg.n_f:
            cur = rg.disk_cursor
            if cur in rg.flushed:
                rg.disk_cursor += 1
                continue
            cur_digest = rg.staged.pop(cur, None)
            if cur_digest is None:
                break
            rg.flushed.set(cur)
            rg.disk_cursor += 1
            rg.local_contiguous[file_index] = max(rg.local_contiguous.get(file_index, 0), rg.disk_cursor)
            if file_index in rg.local_extra:
                rg.local_extra[file_index].discard(cur)
            self._emit(FlushSwarmBlock(origin_id, group_id, rg.transfer_id, file_index, cur, cur_digest))
            rg.cursor_waiting_since = now if rg.disk_cursor < rg.n_f else None
            rg.cursor_urgent_checked = False
        # Giữ `known_hashes` của file đang chạy để luôn phục vụ peer đi sau và xác minh khối đến trễ;
        # chỉ dọn bớt các file cũ đã kết thúc hoàn toàn khi bộ nhớ hash vượt quá ngưỡng hợp lý.
        if len(rg.known_hashes) > 4:
            for old_file in [fi for fi in list(rg.known_hashes) if fi < file_index]:
                # Giữ lại ít nhất file gần nhất trước `file_index` nếu còn peer chậm chưa qua.
                if old_file < file_index - 1:
                    del rg.known_hashes[old_file]
        if rg.disk_cursor < rg.n_f:
            self._schedule_pulls(rg, now)
        return self._drain()

    def block_bad(
        self,
        from_peer_id: str,
        origin_id: str,
        group_id: str,
        file_index: int,
        block_index: int,
        now: float,
    ) -> list[SwarmAction]:
        """Khối nhận từ `from_peer_id` sai hash gốc của A hoặc sai header."""
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        rg = self._receivers.get((origin_id, group_id))
        if rg is None or rg.closed:
            return self._drain()
        if from_peer_id == origin_id:
            # Nguồn gốc A tự gửi sai hash chính mình báo -> hủy nhóm bằng fallback/lỗi ở tầng trên
            if rg.origin_data_open:
                rg.origin_data_open = False
                self._emit(CloseSwarmData(origin_id, origin_id, group_id, self._own_id))
            rg.fallback = True
            self._emit(SwarmFallbackDirect(origin_id, group_id, rg.transfer_id))
            self._close_receiver_group(rg, notify=True, reason="error")
            return self._drain()
        rp = rg.trusted_peers.get(from_peer_id)
        if rp is not None:
            rp.bad_strikes += 1
            if rp.recv_data_open:
                rp.recv_data_open = False
                self._emit(CloseSwarmData(from_peer_id, origin_id, group_id, self._own_id))
            self._requeue_pulls_from(rg, from_peer_id, now)
            if rp.bad_strikes >= SWARM_MAX_BAD_STRIKES:
                rp.banned = True
                rp.joined = False
                if rp.send_data_open:
                    rp.send_data_open = False
                    self._emit(CloseSwarmData(from_peer_id, origin_id, group_id, from_peer_id))
                if from_peer_id in self._controls:
                    self._emit(SendSwarmControl(from_peer_id, SwarmLeave(origin_id, group_id, "error")))
            if (
                file_index == rg.active_file
                and rg.disk_cursor == block_index
                and rg.cursor_waiting_since is None
            ):
                rg.cursor_waiting_since = now
                rg.cursor_urgent_checked = False
            self._schedule_pulls(rg, now)
        return self._drain()

    def _broadcast_have(self, rg: _RecvGroup, file_index: int, blocks: tuple[int, ...]) -> None:
        if not blocks:
            return
        msg = SwarmHave(rg.origin_id, rg.group_id, file_index, blocks)
        if rg.origin_id in self._controls:
            self._emit(SendSwarmControl(rg.origin_id, msg))
        for pid, rp in rg.trusted_peers.items():
            if rp.joined and not rp.left and not rp.banned and pid in self._controls:
                self._emit(SendSwarmControl(pid, msg))

    # ---- Điều phối kéo mảnh (Rarest-First + Cửa sổ trượt + Lỗ khẩn cấp) ----------------------

    def _schedule_pulls(self, rg: _RecvGroup, now: float) -> None:
        if rg.closed or rg.fallback or not rg.joined or rg.active_file >= len(rg.files):
            return
        if rg.disk_cursor >= rg.n_f:
            return
        fidx = rg.active_file
        fmap = rg.known_hashes.get(fidx)
        if not fmap:
            return
        win_end = min(rg.n_f, rg.disk_cursor + SWARM_WINDOW_BLOCKS)
        # Đếm tải đang kéo trên từng nhà cung cấp
        load: dict[str, int] = {}
        for pull in rg.in_flight.values():
            load[pull.provider_id] = load.get(pull.provider_id, 0) + 1
        active_paired = [
            rp
            for pid, rp in rg.trusted_peers.items()
            if rp.joined and not rp.left and not rp.banned and pid in self._controls
        ]
        # Dọn backoff hết hạn
        for b in [blk for blk, until in rg.origin_backoff.items() if now >= until]:
            del rg.origin_backoff[b]
        # Danh sách ứng viên chưa có và chưa kéo trong cửa sổ
        candidates = [
            b
            for b in range(rg.disk_cursor, win_end)
            if b not in rg.flushed and b not in rg.staged and b not in rg.in_flight and b in fmap
        ]
        if not candidates:
            return
        # Tính số peer đang giữ từng khối
        avail_peers: dict[int, list[_RemotePeer]] = {}
        for b in candidates:
            avail_peers[b] = [rp for rp in active_paired if rp.has_block(fidx, b)]

        urgent_hole = (
            rg.disk_cursor in candidates
            and rg.cursor_waiting_since is not None
            and (
                now >= rg.cursor_waiting_since + SWARM_HOLE_URGENT_AFTER
                or len(rg.staged) >= max(1, SWARM_WINDOW_BLOCKS - 2)
                or not active_paired
            )
        )
        # Rank của máy này trong nhóm (cho phân làn cố định theo `b % k` khỏi đụng nhau khi kéo từ A)
        try:
            my_rank = rg.peer_order.index(self._own_id)
        except ValueError:
            my_rank = 0
        group_k = max(1, len(rg.peer_order))

        def sort_key(b: int) -> tuple[int, int, int, int]:
            peers_with_b = len(avail_peers[b])
            if b == rg.disk_cursor and urgent_hole:
                return (0, peers_with_b, 0, b)
            # Ưu tiên kéo khối đã có ở peer tin cậy (rarest-first: availability >= 1 tăng dần)
            if peers_with_b > 0:
                return (1, peers_with_b, 0, b)
            # Khối chưa peer nào có: phân làn cố định theo `b % k == my_rank` khi kéo từ A
            lane_miss = 0 if (b % group_k) == my_rank else 1
            return (2, 0, lane_miss, b)

        candidates.sort(key=sort_key)
        pull_batches: dict[tuple[str, bool], list[int]] = {}
        origin_online = rg.origin_id in self._controls

        for b in candidates:
            if len(rg.in_flight) >= SWARM_MAX_INFLIGHT_TOTAL:
                break
            providers = avail_peers[b]
            chosen: str | None = None
            is_urgent = False
            eligible = [
                rp
                for rp in providers
                if load.get(rp.device_id, 0) < SWARM_MAX_INFLIGHT_PER_PEER
                and rp.pull_backoff.get((fidx, b), 0.0) <= now
            ]
            if eligible:
                # Chọn peer ít tải nhất trong các peer khả dụng đang giữ khối `b`
                eligible.sort(key=lambda rp: (load.get(rp.device_id, 0), rp.device_id))
                chosen = eligible[0].device_id
            elif origin_online and (
                not providers
                or (b == rg.disk_cursor and urgent_hole)
                or all(rp.pull_backoff.get((fidx, b), 0.0) > now for rp in providers)
            ):
                # Chưa có peer tin cậy nào khả dụng giữ `b` (hoặc lỗ đang kẹt): kéo từ A nếu A còn slot.
                # Nếu `active_paired` rỗng (không có peer trung gian tin cậy) hoặc lỗ đang kẹt -> urgent.
                is_urgent = (b == rg.disk_cursor and urgent_hole) or (not active_paired) or bool(providers)
                if not is_urgent and b in rg.origin_backoff:
                    continue
                # Không gửi quá SWARM_MAX_INFLIGHT_PER_PEER khối đồng thời tới A
                if load.get(rg.origin_id, 0) < SWARM_MAX_INFLIGHT_PER_PEER:
                    if not active_paired or is_urgent or (b % group_k) == my_rank:
                        chosen = rg.origin_id
                    elif (
                        not any(
                            load.get(rp.device_id, 0) < SWARM_MAX_INFLIGHT_PER_PEER for rp in active_paired
                        )
                        and load.get(rg.origin_id, 0) == 0
                    ):
                        # Không có peer nào rảnh và A cũng đang hoàn toàn rảnh
                        chosen = rg.origin_id
            if chosen is None:
                continue
            load[chosen] = load.get(chosen, 0) + 1
            pull_batches.setdefault((chosen, is_urgent), []).append(b)

        for (provider_id, is_urgent), blocks in pull_batches.items():
            blocks.sort()
            for start in range(0, len(blocks), SWARM_PULL_BATCH):
                chunk = tuple(blocks[start : start + SWARM_PULL_BATCH])
                seq = rg.next_pull_seq
                rg.next_pull_seq += 1
                for b in chunk:
                    rg.in_flight[b] = _InFlightPull(provider_id, seq, now, is_urgent)
                self._emit(
                    SendSwarmControl(
                        provider_id,
                        SwarmPull(rg.origin_id, rg.group_id, fidx, seq, chunk, urgent=is_urgent),
                    )
                )
                ctl = self._controls.get(provider_id)
                if provider_id == rg.origin_id:
                    if ctl is not None and ctl.client and not rg.origin_data_open:
                        rg.origin_data_open = True
                        rg.origin_data_seq += 1
                        rg.origin_last_at = now
                        self._emit(
                            OpenSwarmData(
                                provider_id, rg.origin_id, rg.group_id, self._own_id, rg.origin_data_seq
                            )
                        )
                    rg.origin_last_at = now
                else:
                    rp = rg.trusted_peers[provider_id]
                    if ctl is not None and ctl.client and not rp.recv_data_open:
                        rp.recv_data_open = True
                        rp.recv_data_seq += 1
                        rp.recv_last_at = now
                        self._emit(
                            OpenSwarmData(
                                provider_id, rg.origin_id, rg.group_id, self._own_id, rp.recv_data_seq
                            )
                        )
                    rp.recv_last_at = now

    # ---- Bộ đếm thời gian (`tick`) -----------------------------------------------------------

    def tick(self, now: float) -> list[SwarmAction]:
        now = _check_now(now)
        self._last_now = max(self._last_now, now)
        for rg in list(self._receivers.values()):
            if rg.closed or rg.fallback or not rg.joined:
                continue
            timed_out = [
                b for b, pull in rg.in_flight.items() if now >= pull.requested_at + SWARM_PULL_TIMEOUT
            ]
            for b in timed_out:
                pull = rg.in_flight.pop(b)
                rp = rg.trusted_peers.get(pull.provider_id)
                if rp is not None:
                    rp.pull_backoff[(rg.active_file, b)] = now + SWARM_PULL_TIMEOUT * 2.0
            for rp in rg.trusted_peers.values():
                if rp.pull_backoff:
                    expired_bk = [bk for bk, until in rp.pull_backoff.items() if now >= until]
                    for bk in expired_bk:
                        del rp.pull_backoff[bk]
            if timed_out and rg.disk_cursor in timed_out and rg.cursor_waiting_since is None:
                rg.cursor_waiting_since = now
                rg.cursor_urgent_checked = False
            for b in [blk for blk, until in rg.origin_backoff.items() if now >= until]:
                del rg.origin_backoff[b]
            # Đóng kết nối dữ liệu nhàn rỗi quá lâu trước khi chạm IDLE_TIMEOUT của lớp mạng
            if (
                rg.origin_data_open
                and not any(p.provider_id == rg.origin_id for p in rg.in_flight.values())
                and now >= rg.origin_last_at + SWARM_IDLE_DATA_CLOSE
            ):
                rg.origin_data_open = False
                self._emit(CloseSwarmData(rg.origin_id, rg.origin_id, rg.group_id, self._own_id))
            for pid, rp in rg.trusted_peers.items():
                if (
                    rp.recv_data_open
                    and not any(p.provider_id == pid for p in rg.in_flight.values())
                    and now >= rp.recv_last_at + SWARM_IDLE_DATA_CLOSE
                ):
                    rp.recv_data_open = False
                    self._emit(CloseSwarmData(pid, rg.origin_id, rg.group_id, self._own_id))
                if rp.send_data_open and now >= rp.send_last_at + SWARM_IDLE_DATA_CLOSE:
                    rp.send_data_open = False
                    self._emit(CloseSwarmData(pid, rg.origin_id, rg.group_id, pid))
            if rg.disk_cursor < rg.n_f:
                self._schedule_pulls(rg, now)
            if (
                rg.cursor_waiting_since is not None
                and now >= rg.cursor_waiting_since + SWARM_HOLE_URGENT_AFTER
            ):
                rg.cursor_urgent_checked = True
        for og in list(self._origins.values()):
            if og.closed:
                continue
            for pid, op in og.peers.items():
                if op.data_open and now >= op.last_data_at + SWARM_IDLE_DATA_CLOSE:
                    op.data_open = False
                    self._emit(CloseSwarmData(pid, self._own_id, og.group_id, pid))
            for fs in og.file_states:
                expired = [b for b, (_, ts) in fs.seeded.items() if now >= ts + SWARM_SEED_DEDUP_TTL]
                for b in expired:
                    del fs.seeded[b]
        return self._drain()
