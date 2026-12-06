"""Kiểm thử toàn diện cho tầng core của Chuyền tay nội bộ (`core/swarm.py`)."""

from __future__ import annotations

import base64
import hashlib
import struct
from collections import deque

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import teleport.core.swarm as swarm_mod
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import (
    BLOCK_SIZE,
    SWARM_BLOCK_HEADER,
    SWARM_BLOCK_TYPE,
    BlockError,
    check_swarm_block,
    pack_swarm_header,
    parse_swarm_header,
)
from teleport.core.merkle import merkle_root
from teleport.core.messages import (
    CAP_SWARM_V1,
    MAX_SWARM_BLOCK_LIST,
    MAX_SWARM_HASH_BATCH,
    MAX_SWARM_PEERS,
    Accept,
    Complete,
    ConnectionKind,
    FileEntry,
    Hello,
    MessageError,
    Offer,
    Resume,
    SwarmDataOpen,
    SwarmHashes,
    SwarmHave,
    SwarmJoin,
    SwarmLeave,
    SwarmOffer,
    SwarmPull,
    SwarmPullReject,
    SwarmState,
    WrongConnectionKind,
    opening_kind,
    parse_message,
    to_dict,
)
from teleport.core.swarm import (
    SWARM_HOLE_URGENT_AFTER,
    SWARM_IDLE_DATA_CLOSE,
    SWARM_MAX_BAD_STRIKES,
    SWARM_PULL_TIMEOUT,
    SWARM_WINDOW_BLOCKS,
    CloseSwarmData,
    FlushSwarmBlock,
    PrefetchOrigin,
    SendOriginComplete,
    SendSwarmControl,
    ServeSwarmBlock,
    SwarmCoordinator,
)
from teleport.core.transfer import CheckSource, CreateTemp, SendMessage, SyncPart, TransferEngine, WriteBlock

DEV_A = "a" * 32
DEV_B = "b" * 32
DEV_C = "c" * 32
DEV_D = "d" * 32
GID = "1" * 32
TID_B = "2" * 32
TID_C = "3" * 32
TID_D = "4" * 32
DIGEST_ZERO = hashlib.sha256(b"x").digest()


def _entries(*sizes: int) -> tuple[FileEntry, ...]:
    return tuple(FileEntry(f"file_{i}.bin", s, 1000) for i, s in enumerate(sizes))


# ---- 1. Wire blocks & messages ---------------------------------------------------------------


def test_swarm_block_header_pack_parse_and_check() -> None:
    assert SWARM_BLOCK_TYPE == 0x03
    assert SWARM_BLOCK_HEADER.size == 45
    raw = pack_swarm_header(2, 5, 4096, DIGEST_ZERO)
    assert len(raw) == 45
    hdr = parse_swarm_header(raw)
    assert hdr.file_index == 2
    assert hdr.index == 5
    assert hdr.length == 4096
    assert hdr.sha256 == DIGEST_ZERO

    sizes = (BLOCK_SIZE, BLOCK_SIZE, 5 * BLOCK_SIZE + 4096)
    check_swarm_block(hdr, sizes)

    with pytest.raises(BlockError):
        parse_swarm_header(b"\x02" + raw[1:])  # type sai (0x02 thay vì 0x03)
    with pytest.raises(BlockError):
        parse_swarm_header(struct.pack("!BIII32s", 0x03, 0, 0, BLOCK_SIZE + 1, DIGEST_ZERO))
    with pytest.raises(BlockError):
        check_swarm_block(parse_swarm_header(pack_swarm_header(3, 0, 10, DIGEST_ZERO)), sizes)
    with pytest.raises(BlockError):
        check_swarm_block(parse_swarm_header(pack_swarm_header(2, 5, 1024, DIGEST_ZERO)), sizes)


def test_swarm_messages_roundtrip_and_limits() -> None:
    hello_plain = Hello(1, DEV_A, "A", "2.0.0", "windows")
    assert "capabilities" not in to_dict(hello_plain)
    hello_sw = Hello(1, DEV_A, "A", "2.0.0", "windows", capabilities=(CAP_SWARM_V1,))
    d_sw = to_dict(hello_sw)
    assert d_sw["capabilities"] == [CAP_SWARM_V1]
    assert parse_message(d_sw) == hello_sw

    open_sw = SwarmDataOpen(DEV_A, GID, DEV_B, 7)
    assert opening_kind(open_sw, has_client_cert=True) is ConnectionKind.DATA
    with pytest.raises(WrongConnectionKind):
        opening_kind(open_sw, has_client_cert=False)

    sw_offer = SwarmOffer(GID, (DEV_B, DEV_C))
    offer = Offer(TID_B, BLOCK_SIZE, _entries(BLOCK_SIZE * 2), delta=True, swarm=sw_offer)
    parsed_offer = parse_message(to_dict(offer))
    assert parsed_offer == offer

    with pytest.raises(MessageError):
        SwarmOffer(GID, tuple(f"{i:032x}" for i in range(MAX_SWARM_PEERS + 1)))

    b64_ok = base64.b64encode(DIGEST_ZERO * 2).decode("ascii")
    msgs = [
        SwarmJoin(DEV_A, GID, TID_B),
        SwarmLeave(DEV_A, GID, "done"),
        SwarmHashes(GID, TID_B, 0, 0, b64_ok),
        SwarmState(DEV_A, GID, 0, 3, (4, 6)),
        SwarmHave(DEV_A, GID, 0, (1, 2)),
        SwarmPull(DEV_A, GID, 0, 1, (0, 2), urgent=True),
        SwarmPullReject(DEV_A, GID, 0, 1, (0,), "unavailable"),
    ]
    for msg in msgs:
        assert parse_message(to_dict(msg)) == msg

    too_many_hashes = base64.b64encode(DIGEST_ZERO * (MAX_SWARM_HASH_BATCH + 1)).decode("ascii")
    with pytest.raises(MessageError):
        parse_message(
            {
                "type": "swarm_hashes",
                "group_id": GID,
                "transfer_id": TID_B,
                "file_index": 0,
                "start_block": 0,
                "hashes": too_many_hashes,
            }
        )

    with pytest.raises(MessageError):
        SwarmHave(DEV_A, GID, 0, tuple(range(MAX_SWARM_BLOCK_LIST + 1)))


# ---- 2. Trust Ring, Hashing Auth, Ban & Routing ---------------------------------------------


def test_trust_ring_filters_untrusted_peers() -> None:
    """C ghép đôi với A và D, KHÔNG ghép đôi với B -> C chỉ kéo từ A và D."""
    files = _entries(4 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.control_up(DEV_D, client=True, now=1.0)

    coord_c.register_receiver(
        DEV_A,
        GID,
        TID_C,
        files,
        peers=(DEV_B, DEV_C, DEV_D),
        trusted_peer_ids=(DEV_A, DEV_D),
        now=1.0,
    )
    acts = coord_c.join_receiver(DEV_A, GID, now=2.0)
    sent_targets = {a.device_id for a in acts if isinstance(a, SendSwarmControl)}
    assert DEV_A in sent_targets
    assert DEV_D in sent_targets
    assert DEV_B not in sent_targets

    # B giả mạo nhắn tin nhóm sang C cũng bị chặn hoàn toàn
    acts_b = coord_c.on_message(DEV_B, SwarmJoin(DEV_A, GID, TID_B), now=3.0)
    assert acts_b == []
    assert not coord_c.peer_allows_serve(DEV_A, GID, DEV_B)
    assert coord_c.peer_allows_serve(DEV_A, GID, DEV_D)


def test_rogue_non_origin_swarm_hashes_are_ignored() -> None:
    """Peer B không thể bơm `SwarmHashes` giả sang C; chỉ chấp nhận `SwarmHashes` từ `origin_id`."""
    files = _entries(2 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.control_up(DEV_B, client=True, now=1.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=1.0)
    coord_c.join_receiver(DEV_A, GID, now=2.0)

    fake_b64 = base64.b64encode(DIGEST_ZERO).decode("ascii")
    acts = coord_c.on_message(DEV_B, SwarmHashes(GID, TID_C, 0, 0, fake_b64), now=3.0)
    assert acts == []
    assert coord_c.expected_digest(DEV_A, GID, 0, 0) is None

    # Đúng từ A mới được nhận
    coord_c.on_message(DEV_A, SwarmHashes(GID, TID_C, 0, 0, fake_b64), now=4.0)
    assert coord_c.expected_digest(DEV_A, GID, 0, 0) == DIGEST_ZERO


def test_bad_block_ban_and_reroute_to_origin() -> None:
    files = _entries(3 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.control_up(DEV_B, client=True, now=1.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=1.0)
    coord_c.join_receiver(DEV_A, GID, now=2.0)

    h = [hashlib.sha256(f"blk{i}".encode()).digest() for i in range(3)]
    coord_c.on_message(DEV_B, SwarmHave(DEV_A, GID, 0, (0, 1, 2)), now=2.05)
    acts = coord_c.on_message(
        DEV_A,
        SwarmHashes(GID, TID_C, 0, 0, base64.b64encode(b"".join(h)).decode("ascii")),
        now=2.1,
    )
    pulls_to_b = [
        a
        for a in acts
        if isinstance(a, SendSwarmControl) and isinstance(a.message, SwarmPull) and a.device_id == DEV_B
    ]
    assert pulls_to_b

    # B gửi hỏng SWARM_MAX_BAD_STRIKES lần -> bị ban & phát SwarmLeave("error") + chuyển sang kéo từ A
    for strike in range(1, SWARM_MAX_BAD_STRIKES + 1):
        b_acts = coord_c.block_bad(DEV_B, DEV_A, GID, 0, 0, now=3.0 + strike)
    leaves = [
        a
        for a in b_acts
        if isinstance(a, SendSwarmControl) and isinstance(a.message, SwarmLeave) and a.device_id == DEV_B
    ]
    assert leaves and leaves[0].message.reason == "error"
    assert not coord_c.peer_allows_serve(DEV_A, GID, DEV_B)
    rerouted_a = [
        a
        for a in b_acts
        if isinstance(a, SendSwarmControl) and isinstance(a.message, SwarmPull) and a.device_id == DEV_A
    ]
    assert rerouted_a


def test_out_of_order_blocks_stage_and_flush_strictly_in_sequence() -> None:
    """Nhận khối ngược thứ tự giữ nguyên trần staging và chỉ `FlushSwarmBlock` 0, 1, 2... liên tiếp."""
    n = 6
    files = _entries(n * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=1.0)
    coord_c.join_receiver(DEV_A, GID, now=2.0)

    h = [hashlib.sha256(f"blk{i}".encode()).digest() for i in range(n)]
    coord_c.on_message(
        DEV_A,
        SwarmHashes(GID, TID_C, 0, 0, base64.b64encode(b"".join(h)).decode("ascii")),
        now=2.1,
    )

    # Giao ngược 5, 4, 3, 2, 1 trước khi giao 0
    for b in range(n - 1, 0, -1):
        acts = coord_c.block_received(DEV_A, DEV_A, GID, 0, b, h[b], now=3.0 + 0.1 * (n - b))
        assert not [a for a in acts if isinstance(a, FlushSwarmBlock)]
    assert coord_c.receiver_staging_count() == n - 1
    assert coord_c.receiver_staging_count() <= SWARM_WINDOW_BLOCKS

    # Khi khối 0 tới: xả một lèo 0, 1, 2, 3, 4, 5 đúng thứ tự
    acts = coord_c.block_received(DEV_A, DEV_A, GID, 0, 0, h[0], now=4.0)
    flushes = [a.block_index for a in acts if isinstance(a, FlushSwarmBlock)]
    assert flushes == [0, 1, 2, 3, 4, 5]
    assert coord_c.receiver_staging_count() == 0


def test_origin_complete_respects_peer_file_index_and_late_joiner() -> None:
    """`SendOriginComplete` chỉ gửi cho peer đã `SwarmJoin` VÀ đang ở đúng `file_index`."""
    files = _entries(BLOCK_SIZE, BLOCK_SIZE)
    coord_a = SwarmCoordinator(DEV_A)
    coord_a.control_up(DEV_B, client=False, now=1.0)
    coord_a.control_up(DEV_C, client=False, now=1.0)
    coord_a.start_origin(GID, files, [(DEV_B, TID_B), (DEV_C, TID_C)], now=1.0)

    # Chỉ B join; C chưa bấm Nhận!
    acts = coord_a.on_message(DEV_B, SwarmJoin(DEV_A, GID, TID_B), now=2.0)
    assert any(isinstance(a, PrefetchOrigin) and a.file_index == 0 for a in acts)

    h0 = hashlib.sha256(b"file0").digest()
    h1 = hashlib.sha256(b"file1").digest()
    acts = coord_a.origin_prefetched(GID, 0, 0, h0, h0, now=2.5)
    completes = [a for a in acts if isinstance(a, SendOriginComplete)]
    assert [(c.device_id, c.file_index) for c in completes] == [(DEV_B, 0)]
    # C chưa join nên tuyệt đối không nhận SendOriginComplete trước Accept!

    # B xong file 0 và sang file 1
    acts = coord_a.on_message(DEV_B, SwarmState(DEV_A, GID, 1, 0, ()), now=3.0)
    assert any(isinstance(a, PrefetchOrigin) and a.file_index == 1 for a in acts)
    acts = coord_a.origin_prefetched(GID, 1, 0, h1, h1, now=3.5)
    completes = [a for a in acts if isinstance(a, SendOriginComplete)]
    assert [(c.device_id, c.file_index) for c in completes] == [(DEV_B, 1)]

    # Giờ C mới join (đang ở file 0) -> C nhận ngay SendOriginComplete của file 0 (KHÔNG phải file 1!)
    acts_c0 = coord_a.on_message(DEV_C, SwarmJoin(DEV_A, GID, TID_C), now=4.0)
    comp_c0 = [a for a in acts_c0 if isinstance(a, SendOriginComplete)]
    assert [(c.device_id, c.file_index) for c in comp_c0] == [(DEV_C, 0)]
    # Khi C chuyển sang file 1 -> C mới nhận SendOriginComplete của file 1
    acts_c1 = coord_a.on_message(DEV_C, SwarmState(DEV_A, GID, 1, 0, ()), now=5.0)
    comp_c1 = [a for a in acts_c1 if isinstance(a, SendOriginComplete)]
    assert [(c.device_id, c.file_index) for c in comp_c1] == [(DEV_C, 1)]


def test_temporary_origin_disconnect_keeps_peer_relay_alive() -> None:
    """Khi A rớt tạm (hoặc tạm dừng `suspended`), C vẫn kéo tiếp mảnh đã có từ B."""
    files = _entries(3 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.control_up(DEV_B, client=True, now=1.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=1.0)
    coord_c.join_receiver(DEV_A, GID, now=2.0)

    h = [hashlib.sha256(f"d{i}".encode()).digest() for i in range(3)]
    coord_c.on_message(
        DEV_A,
        SwarmHashes(GID, TID_C, 0, 0, base64.b64encode(b"".join(h)).decode("ascii")),
        now=2.1,
    )
    coord_c.on_message(DEV_B, SwarmJoin(DEV_A, GID, TID_B), now=2.1)
    # A mất kết nối điều khiển ở t=2.2 (hoặc A gửi SwarmLeave("suspended"))
    coord_c.control_lost(DEV_A, now=2.2)
    assert coord_c.is_receiver(DEV_A, GID)

    # B báo có khối 0, 1, 2 -> C tự động kéo toàn bộ 0, 1, 2 từ B mà không cần A online!
    acts = coord_c.on_message(DEV_B, SwarmHave(DEV_A, GID, 0, (0, 1, 2)), now=2.5)
    pulls_b = [
        a
        for a in acts
        if isinstance(a, SendSwarmControl) and isinstance(a.message, SwarmPull) and a.device_id == DEV_B
    ]
    assert pulls_b
    pulled_blocks = {b for p in pulls_b for b in p.message.blocks}
    assert pulled_blocks == {0, 1, 2}

    # Nhưng nếu A chủ động hủy (`user`), nhóm đóng ngay
    coord_c.on_message(DEV_A, SwarmLeave(DEV_A, GID, "user"), now=3.0)
    assert not coord_c.is_receiver(DEV_A, GID)


def test_tick_handles_pull_timeout_and_idle_data_close() -> None:
    files = _entries(2 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.control_up(DEV_B, client=True, now=1.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=1.0)
    coord_c.join_receiver(DEV_A, GID, now=1.0)
    h = [hashlib.sha256(f"k{i}".encode()).digest() for i in range(2)]
    coord_c.on_message(
        DEV_A,
        SwarmHashes(GID, TID_C, 0, 0, base64.b64encode(b"".join(h)).decode("ascii")),
        now=1.1,
    )
    # C nhận đủ khối từ B xong, ngưng hoạt động dữ liệu -> sau SWARM_IDLE_DATA_CLOSE phải đóng data pipe
    coord_c.on_message(DEV_B, SwarmState(DEV_A, GID, 0, 2, ()), now=1.2)
    acts_b = coord_c.block_received(DEV_B, DEV_A, GID, 0, 0, h[0], now=1.3)
    acts_b2 = coord_c.block_received(DEV_B, DEV_A, GID, 0, 1, h[1], now=1.4)
    _ = acts_b, acts_b2
    # Đặt lại mở nối nhàn rỗi tới B
    coord_c.data_opened(DEV_B, DEV_A, GID, DEV_C, 1, now=1.4)
    w = coord_c.next_wakeup()
    assert w is not None and w <= 1.4 + SWARM_IDLE_DATA_CLOSE + 0.01
    t_acts = coord_c.tick(now=1.4 + SWARM_IDLE_DATA_CLOSE + 0.1)
    assert any(isinstance(a, CloseSwarmData) and a.device_id == DEV_B for a in t_acts)


# ---- 3. Property-Based Fuzzing (Hypothesis): hội tụ & bất biến không kẹt --------------------


@given(
    n_blocks=st.integers(min_value=1, max_value=24),
    drop_mid=st.booleans(),
    seed=st.integers(min_value=0, max_value=10_000),
)
@settings(max_examples=25, deadline=None)
def test_property_swarm_cluster_converges_and_respects_sequential_flush(
    n_blocks: int, drop_mid: bool, seed: int
) -> None:
    """Mô phỏng 1 nguồn A và 3 máy nhận B, C, D giao message đảo lộn / rớt C giữa chừng."""
    import random

    rng = random.Random(seed)
    payloads = [f"block-{i}-{seed}".encode() for i in range(n_blocks)]
    digests = [hashlib.sha256(p).digest() for p in payloads]
    # Cỡ giả lập dùng block_count = n_blocks (nếu >1 dùng bội BLOCK_SIZE)
    size = n_blocks * BLOCK_SIZE
    files = _entries(size)

    coords = {
        DEV_A: SwarmCoordinator(DEV_A),
        DEV_B: SwarmCoordinator(DEV_B),
        DEV_C: SwarmCoordinator(DEV_C),
        DEV_D: SwarmCoordinator(DEV_D),
    }
    tids = {DEV_B: TID_B, DEV_C: TID_C, DEV_D: TID_D}
    recvs = [DEV_B, DEV_C, DEV_D]
    now = 1.0

    # Đấu nối ControlChannel đầy đủ
    for i, p1 in enumerate([DEV_A, *recvs]):
        for p2 in [DEV_A, *recvs][i + 1 :]:
            coords[p1].control_up(p2, client=True, now=now)
            coords[p2].control_up(p1, client=False, now=now)

    coords[DEV_A].start_origin(GID, files, [(d, tids[d]) for d in recvs], now=now)
    for d in recvs:
        coords[d].register_receiver(DEV_A, GID, tids[d], files, tuple(recvs), (DEV_A, *recvs), now=now)

    flushed_seq: dict[str, list[int]] = {d: [] for d in recvs}
    origin_served = 0
    origin_complete_sent: set[str] = set()
    net_queue: deque[tuple[str, str, object]] = deque()  # (sender, receiver, msg_or_block)

    def pump(sender: str, acts: list) -> None:
        nonlocal origin_served
        for act in acts:
            if isinstance(act, SendSwarmControl):
                net_queue.append((sender, act.device_id, ("ctrl", act.message)))
            elif isinstance(act, PrefetchOrigin):
                assert sender == DEV_A
                end = act.start_block + act.count
                d_bytes = b"".join(digests[act.start_block : end])
                root = merkle_root(b"".join(digests)) if end == n_blocks else None
                res = coords[DEV_A].origin_prefetched(
                    GID, act.file_index, act.start_block, d_bytes, root, now
                )
                pump(DEV_A, res)
            elif isinstance(act, ServeSwarmBlock):
                if sender == DEV_A:
                    origin_served += 1
                net_queue.append((sender, act.device_id, ("blk", act.file_index, act.block_index)))
            elif isinstance(act, FlushSwarmBlock):
                assert act.block_index == len(flushed_seq[sender])
                assert act.digest == digests[act.block_index]
                flushed_seq[sender].append(act.block_index)
            elif isinstance(act, SendOriginComplete):
                origin_complete_sent.add(act.device_id)

    for d in recvs:
        pump(d, coords[d].join_receiver(DEV_A, GID, now=now))

    dropped_c = False
    steps = 0
    while steps < 2000:
        steps += 1
        now += 0.25
        if drop_mid and not dropped_c and len(flushed_seq[DEV_C]) >= max(1, n_blocks // 3):
            dropped_c = True
            for peer in (DEV_A, DEV_B, DEV_D):
                pump(peer, coords[peer].control_lost(DEV_C, now=now))
                pump(DEV_C, coords[DEV_C].control_lost(peer, now=now))
            coords[DEV_C].close_receiver(DEV_A, GID, "cancelled", now=now, notify=False)
            recvs_active = [DEV_B, DEV_D]
        elif dropped_c:
            recvs_active = [DEV_B, DEV_D]
        else:
            recvs_active = recvs

        if all(len(flushed_seq[d]) == n_blocks for d in recvs_active):
            break

        if net_queue:
            # Xáo trộn nhẹ 2 phần tử đầu để giả lập jitter mạng
            if len(net_queue) > 1 and rng.random() < 0.3:
                net_queue.rotate(-1)
            sender, target, item = net_queue.popleft()
            if dropped_c and (sender == DEV_C or target == DEV_C):
                continue
            if item[0] == "ctrl":
                pump(target, coords[target].on_message(sender, item[1], now=now))
            else:
                _, fidx, bidx = item
                pump(
                    target,
                    coords[target].block_received(sender, DEV_A, GID, fidx, bidx, digests[bidx], now=now),
                )
        else:
            for d in [DEV_A, *recvs_active]:
                pump(d, coords[d].tick(now=now))

    final_recvs = [DEV_B, DEV_D] if dropped_c else recvs
    for d in final_recvs:
        assert flushed_seq[d] == list(range(n_blocks))
        assert d in origin_complete_sent
    assert max(coords[d].receiver_staging_count() for d in final_recvs) <= SWARM_WINDOW_BLOCKS


def test_transfer_engine_swarm_flushed_and_fallback_resume() -> None:
    """`TransferEngine` giữ im lặng `Resume` khi `swarm_active=True`, nhận `swarm_block_flushed` tuần tự
    và fallback sang `Resume` 1-1 kèm `unhashed` khi `swarm_fallback_to_direct` được gọi."""
    files = _entries(3 * BLOCK_SIZE)
    eng_a = TransferEngine(DEV_A, receiving=False)
    eng_b = TransferEngine(DEV_B, receiving=True)
    eng_a.control_up(DEV_B, 1, True, now=1.0)
    eng_b.control_up(DEV_A, 1, False, now=1.0)

    swarm = SwarmOffer(GID, (DEV_B, DEV_C))
    acts_a = eng_a.send(DEV_B, TID_B, files, now=1.1, swarm=swarm)
    offer = next(a.message for a in acts_a if isinstance(a, SendMessage) and isinstance(a.message, Offer))

    eng_b.message(DEV_A, 1, offer, now=1.2)
    eng_b.space_checked(DEV_A, TID_B, 100 * BLOCK_SIZE, None, check_id=1, now=1.3)
    acts_dec = eng_b.decide(DEV_A, TID_B, True, now=1.4)
    assert any(isinstance(a, CreateTemp) for a in acts_dec)

    # Khi `temp_created`: gửi `Accept`, KHÔNG gửi `Resume` (vì `swarm_active=True`)
    acts_tc = eng_b.temp_created(DEV_A, TID_B, now=1.5)
    sent_b = [a.message for a in acts_tc if isinstance(a, SendMessage)]
    assert any(isinstance(m, Accept) for m in sent_b)
    assert not any(isinstance(m, Resume) for m in sent_b)

    # Nhận khối 0 qua swarm -> phát WriteBlock
    acts_fl = eng_b.swarm_block_flushed(DEV_A, TID_B, 0, 0, DIGEST_ZERO, now=1.6)
    assert any(isinstance(a, WriteBlock) and a.index == 0 for a in acts_fl)
    # Nhảy cóc khối 2 trước khối 1 bị cấm (giữ bất biến cấm tạo lỗ)
    with pytest.raises(ValueError):
        eng_b.swarm_block_flushed(DEV_A, TID_B, 0, 2, DIGEST_ZERO, now=1.7)

    # Fallback về 1-1: đẩy SyncPart cho khối chưa fsync, sau khi `synced` mới phát `Resume` bật bit 0
    acts_fb = eng_b.swarm_fallback_to_direct(DEV_A, TID_B, now=1.8)
    sync_act = next(a for a in acts_fb if isinstance(a, SyncPart))
    acts_sy = eng_b.synced(DEV_A, TID_B, 0, sync_act.token, now=1.85)
    resume = next(a.message for a in acts_sy if isinstance(a, SendMessage) and isinstance(a.message, Resume))
    assert Bitfield.from_base64(resume.bitfield, 3).to_bytes()[0] & 0x80

    # Nếu B lại nhận đủ ở khối khác từ A qua swarm -> `swarm_send_complete` phát Complete
    acts_comp = eng_a.swarm_send_complete(DEV_B, TID_B, 0, DIGEST_ZERO, now=1.9)
    assert any(isinstance(a, SendMessage) and isinstance(a.message, Complete) for a in acts_comp)
    assert acts_comp[0].message.merkle_root == DIGEST_ZERO.hex()
    # A nhận `Resume` toàn bộ của B -> phát CheckSource kèm unhashed không lỗi
    acts_res = eng_a.message(
        DEV_B,
        1,
        Resume(TID_B, 0, 1, Bitfield.from_base64("4A==", 3).to_base64()),
        now=2.0,
    )
    assert acts_res is not None
    assert not any(isinstance(a, CheckSource) for a in acts_res)  # partial, sẽ mở OpenData 1-1


def test_next_wakeup_clears_cursor_urgent_when_tick_cannot_schedule() -> None:
    """`next_wakeup()` không quay vòng tại hạn khẩn cấp nếu `tick()` chưa xếp lịch được lỗ."""
    files = _entries(3 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=2.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=2.0)
    coord_c.join_receiver(DEV_A, GID, now=2.0)

    # Chưa có `SwarmHashes` nên `_schedule_pulls()` thoát sớm
    due = coord_c.next_wakeup()
    assert due == pytest.approx(2.0 + SWARM_HOLE_URGENT_AFTER)
    assert due is not None

    coord_c.tick(due)
    after = coord_c.next_wakeup()
    assert after is None or after > due

    # Khi hash tới sau đó, khối 0 vẫn được ưu tiên kéo khẩn cấp từ A
    h = [hashlib.sha256(f"u{i}".encode()).digest() for i in range(3)]
    acts = coord_c.on_message(
        DEV_A,
        SwarmHashes(GID, TID_C, 0, 0, base64.b64encode(b"".join(h)).decode("ascii")),
        now=due + 0.05,
    )
    pulls_a = [
        a.message
        for a in acts
        if isinstance(a, SendSwarmControl) and isinstance(a.message, SwarmPull) and a.device_id == DEV_A
    ]
    assert pulls_a and pulls_a[0].urgent and 0 in pulls_a[0].blocks


def test_next_wakeup_ignores_idle_close_while_pull_in_flight(monkeypatch: pytest.MonkeyPatch) -> None:
    """`next_wakeup()` không trả hạn đóng kết nối nhàn rỗi khi provider vẫn còn khối `in_flight`."""
    monkeypatch.setattr(swarm_mod, "SWARM_IDLE_DATA_CLOSE", 1.0)
    assert SWARM_PULL_TIMEOUT > swarm_mod.SWARM_IDLE_DATA_CLOSE

    files = _entries(2 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.control_up(DEV_B, client=True, now=1.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=2.0)
    coord_c.join_receiver(DEV_A, GID, now=2.0)

    h = [hashlib.sha256(f"f{i}".encode()).digest() for i in range(2)]
    coord_c.on_message(DEV_B, SwarmHave(DEV_A, GID, 0, (0, 1)), now=2.0)
    coord_c.on_message(
        DEV_A,
        SwarmHashes(GID, TID_C, 0, 0, base64.b64encode(b"".join(h)).decode("ascii")),
        now=2.0,
    )

    # Tại 3.0s đã chạm mốc đóng nhàn rỗi 1.0s nhưng pull từ B và A còn hiệu lực tới 4.5s
    check_at = 2.0 + 1.0
    due_before = coord_c.next_wakeup()
    assert due_before is not None and due_before > check_at

    coord_c.tick(check_at)
    due_after = coord_c.next_wakeup()
    assert due_after is not None and due_after > check_at


def test_tick_prunes_expired_origin_backoff_after_cursor_reaches_end() -> None:
    """`tick()` vẫn dọn `origin_backoff` quá hạn kể cả khi `disk_cursor >= n_f`."""
    files = _entries(2 * BLOCK_SIZE)
    coord_c = SwarmCoordinator(DEV_C)
    coord_c.control_up(DEV_A, client=True, now=1.0)
    coord_c.control_up(DEV_B, client=True, now=1.0)
    coord_c.register_receiver(DEV_A, GID, TID_C, files, (DEV_B, DEV_C), (DEV_A, DEV_B), now=2.0)
    coord_c.join_receiver(DEV_A, GID, now=2.0)

    h = [hashlib.sha256(f"b{i}".encode()).digest() for i in range(2)]
    acts = coord_c.on_message(
        DEV_A,
        SwarmHashes(GID, TID_C, 0, 0, base64.b64encode(b"".join(h)).decode("ascii")),
        now=2.0,
    )
    pulls_a = [
        a.message
        for a in acts
        if isinstance(a, SendSwarmControl) and isinstance(a.message, SwarmPull) and a.device_id == DEV_A
    ]
    assert pulls_a

    # Nguồn gốc A từ chối với `already_seeded` -> tạo `origin_backoff`
    reject_at = 2.1
    coord_c.on_message(
        DEV_A,
        SwarmPullReject(DEV_A, GID, 0, pulls_a[0].seq, pulls_a[0].blocks, "already_seeded"),
        now=reject_at,
    )
    # Toàn bộ file nhận xong qua B trước khi backoff hết hạn -> `disk_cursor == n_f`
    for idx in range(2):
        coord_c.block_received(DEV_B, DEV_A, GID, 0, idx, h[idx], now=2.15)

    due = coord_c.next_wakeup()
    assert due == pytest.approx(reject_at + SWARM_HOLE_URGENT_AFTER)
    assert due is not None

    coord_c.tick(due)
    after = coord_c.next_wakeup()
    assert after is None or after > due
