"""Kiểm thử giao thức tạm dừng/tiếp tục (`pause-v1`) và ưu tiên hàng chờ trong `TransferEngine`."""

from __future__ import annotations

import pytest

from teleport.core.messages import (
    DataOpen,
    FileEntry,
    Resume,
    TransferPause,
    TransferResume,
    parse_message,
    to_dict,
)
from teleport.core.transfer import (
    CloseData,
    Direction,
    OpenData,
    SendMessage,
    StatusChanged,
    TransferEngine,
    TransferKey,
    TransferStatus,
)

OWN = "1" * 32
PEER = "2" * 32
TID_1 = "a" * 32
TID_2 = "b" * 32
TID_3 = "c" * 32


def _make_engine(own_id: str = OWN) -> TransferEngine:
    eng = TransferEngine(own_id, receiving=True)
    eng.restore(receives=(), tombstones=(), done=(), now=0.0)
    return eng


def test_transfer_pause_resume_wire_roundtrip() -> None:
    p = TransferPause(TID_1)
    r = TransferResume(TID_1)
    assert parse_message(to_dict(p)) == p
    assert parse_message(to_dict(r)) == r


def test_pause_and_resume_transfer_both_sides() -> None:
    sender = _make_engine(OWN)
    receiver = _make_engine(PEER)
    sender.control_up(PEER, 1, True, 1.0)
    receiver.control_up(OWN, 1, False, 1.0)

    files = (FileEntry("big.bin", 2 * 1024 * 1024, 1_700_000_000_000),)
    s_actions = sender.send(PEER, TID_1, files, 2.0)
    offer = next(a.message for a in s_actions if isinstance(a, SendMessage))

    r_actions = receiver.message(OWN, 1, offer, 2.1)
    check = next(a for a in r_actions if a.__class__.__name__ == "CheckSpace")
    receiver.space_checked(OWN, TID_1, 100 * 1024 * 1024, None, 2.2, check_id=check.check_id)
    receiver.decide(OWN, TID_1, True, 2.25)
    r_actions = receiver.temp_created(OWN, TID_1, 2.3)
    res_msg = next(
        a.message for a in r_actions if isinstance(a, SendMessage) and isinstance(a.message, Resume)
    )
    sender.message(PEER, 1, res_msg, 2.4)

    r_key = TransferKey(OWN, Direction.RECEIVE, TID_1)
    s_key = TransferKey(PEER, Direction.SEND, TID_1)
    assert receiver.info(r_key).status is TransferStatus.TRANSFERRING
    assert sender.info(s_key).status is TransferStatus.TRANSFERRING

    # Bên nhận tạm dừng -> phát TransferPause và chuyển PAUSED
    p_actions = receiver.pause_transfer(r_key, 3.0, notify_peer=True)
    pause_msg = next(a.message for a in p_actions if isinstance(a, SendMessage))
    assert isinstance(pause_msg, TransferPause)
    assert receiver.info(r_key).status is TransferStatus.PAUSED
    assert any(
        isinstance(a, object) and getattr(a, "event", None) == StatusChanged(r_key, TransferStatus.PAUSED)
        for a in p_actions
    )

    # Bên gửi nhận TransferPause -> chuyển PAUSED và từ chối data_open mới
    sender.message(PEER, 1, pause_msg, 3.1)
    assert sender.info(s_key).status is TransferStatus.PAUSED
    # Khi tạm dừng, không hẹn hết hạn lúc offline
    sender.control_lost(PEER, 1, 4.0)
    assert sender.next_wakeup() is None
    sender.tick(100_000.0)
    assert sender.info(s_key) is not None
    assert sender.info(s_key).status is TransferStatus.PAUSED

    # Nối lại kênh điều khiển: lượt vẫn PAUSED, không tự phát Resume
    sender.control_up(PEER, 2, True, 100_001.0)
    r_up = receiver.control_up(OWN, 2, False, 100_001.0)
    assert not any(isinstance(a, SendMessage) and isinstance(a.message, Resume) for a in r_up)
    assert receiver.info(r_key).status is TransferStatus.PAUSED

    # Bên nhận tiếp tục -> gửi TransferResume + Resume mới
    res_actions = receiver.resume_transfer(r_key, 100_002.0, notify_peer=True)
    tr_msg = next(
        a.message for a in res_actions if isinstance(a, SendMessage) and isinstance(a.message, TransferResume)
    )
    resume2 = next(
        a.message for a in res_actions if isinstance(a, SendMessage) and isinstance(a.message, Resume)
    )
    assert receiver.info(r_key).status is TransferStatus.TRANSFERRING

    # Bên gửi nhận TransferResume rồi Resume -> chuyển TRANSFERRING và mở kênh dữ liệu
    sender.message(PEER, 2, tr_msg, 100_002.1)
    assert sender.info(s_key).status is TransferStatus.TRANSFERRING
    s_res = sender.message(PEER, 2, resume2, 100_002.2)
    assert any(isinstance(a, OpenData) for a in s_res)


def test_paused_sender_rejects_incoming_data_open() -> None:
    sender = _make_engine(OWN)
    sender.control_up(PEER, 1, False, 1.0)
    files = (FileEntry("a.bin", 1024, 1_700_000_000_000),)
    sender.send(PEER, TID_1, files, 2.0)
    s_key = TransferKey(PEER, Direction.SEND, TID_1)
    sender.pause_transfer(s_key, 2.5, notify_peer=False)
    actions = sender.incoming_data(PEER, 99, DataOpen(TID_1, 0, 1), 3.0)
    assert any(isinstance(a, CloseData) and a.data_id == 99 for a in actions)


def test_prioritize_queued_moves_send_behind_active() -> None:
    sender = _make_engine(OWN)
    sender.control_up(PEER, 1, True, 1.0)
    f = (FileEntry("x.bin", 512, 1_700_000_000_000),)
    sender.send(PEER, TID_1, f, 2.0)
    sender.send(PEER, TID_2, f, 2.1)
    sender.send(PEER, TID_3, f, 2.2)

    assert [t.key.transfer_id for t in sender.transfers()] == [TID_1, TID_2, TID_3]
    assert sender.info(TransferKey(PEER, Direction.SEND, TID_3)).status is TransferStatus.QUEUED

    sender.prioritize_queued(TransferKey(PEER, Direction.SEND, TID_3), 3.0)
    assert [t.key.transfer_id for t in sender.transfers()] == [TID_1, TID_3, TID_2]

    # Gọi ưu tiên lượt đầu không đổi thứ tự
    sender.prioritize_queued(TransferKey(PEER, Direction.SEND, TID_1), 3.1)
    assert [t.key.transfer_id for t in sender.transfers()] == [TID_1, TID_3, TID_2]


def test_pause_non_running_receive_is_noop() -> None:
    receiver = _make_engine(PEER)
    receiver.control_up(OWN, 1, False, 1.0)
    r_key = TransferKey(OWN, Direction.RECEIVE, TID_1)
    assert receiver.pause_transfer(r_key, 2.0) == []
    with pytest.raises(TypeError):
        receiver.pause_transfer("bad", 2.0)  # type: ignore[arg-type]


def test_early_sender_pause_before_receiver_running_does_not_deadlock_on_resume() -> None:
    """Sender pauses while receiver is still in OFFER/WAITING -> TransferPause ignored on receiver,
    initial Resume ignored on paused sender -> later TransferResume MUST resync receiver."""
    sender = _make_engine(OWN)
    receiver = _make_engine(PEER)
    sender.control_up(PEER, 1, True, 1.0)
    receiver.control_up(OWN, 1, False, 1.0)

    files = (FileEntry("big.bin", 2 * 1024 * 1024, 1_700_000_000_000),)
    s_actions = sender.send(PEER, TID_1, files, 2.0)
    offer = next(a.message for a in s_actions if isinstance(a, SendMessage))

    # Receiver receives offer (not yet RUNNING)
    r_actions = receiver.message(OWN, 1, offer, 2.1)
    check = next(a for a in r_actions if a.__class__.__name__ == "CheckSpace")

    # Sender pauses early and sends TransferPause while receiver is not yet RUNNING
    s_key = TransferKey(PEER, Direction.SEND, TID_1)
    p_actions = sender.pause_transfer(s_key, 2.15, notify_peer=True)
    pause_msg = next(a.message for a in p_actions if isinstance(a, SendMessage))
    assert isinstance(pause_msg, TransferPause)
    receiver.message(OWN, 1, pause_msg, 2.16)

    # Receiver now accepts & enters RUNNING, emits initial Resume (which paused sender drops!)
    receiver.space_checked(OWN, TID_1, 100 * 1024 * 1024, None, 2.2, check_id=check.check_id)
    receiver.decide(OWN, TID_1, True, 2.25)
    r_actions = receiver.temp_created(OWN, TID_1, 2.3)
    res_msg = next(
        a.message for a in r_actions if isinstance(a, SendMessage) and isinstance(a.message, Resume)
    )
    assert sender.message(PEER, 1, res_msg, 2.4) == []

    # Sender resumes -> emits TransferResume -> receiver MUST emit a fresh Resume even though not paused!
    res_actions = sender.resume_transfer(s_key, 3.0, notify_peer=True)
    tr_msg = next(
        a.message for a in res_actions if isinstance(a, SendMessage) and isinstance(a.message, TransferResume)
    )
    r_resync = receiver.message(OWN, 1, tr_msg, 3.1)
    res_msg2 = next(
        (a.message for a in r_resync if isinstance(a, SendMessage) and isinstance(a.message, Resume)),
        None,
    )
    assert res_msg2 is not None
    s_serve = sender.message(PEER, 1, res_msg2, 3.2)
    assert any(isinstance(a, OpenData) for a in s_serve)
