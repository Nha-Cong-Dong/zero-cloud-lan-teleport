"""Kiểm thử máy trạng thái sans-IO `teleport.core.quick_receive` và bản ghi TXT `qrecv=1`."""

from __future__ import annotations

from teleport.core.discovery import build_txt, parse_txt
from teleport.core.messages import (
    CAP_QUICK_RECV_V1,
    ConnectionKind,
    QuickDataOpen,
    QuickOpen,
    QuickReady,
    allowed_types,
    opening_kind,
    parse_message,
    to_dict,
)
from teleport.core.quick_receive import (
    DEFAULT_QUICK_TTL,
    MAX_CONCURRENT_QUICK_SESSIONS,
    MAX_QUICK_TTL,
    MIN_QUICK_TTL,
    QuickReceiveGate,
    quick_peer_id,
    short_quick_code,
)

DEV_A = "a" * 32
DEV_B = "b" * 32
DEV_C = "c" * 32
TOKEN_1 = "1" * 64
TOKEN_2 = "2" * 64
TOKEN_3 = "3" * 64


def test_quick_messages_roundtrip_and_security():
    qo = QuickOpen()
    assert parse_message(to_dict(qo)) == qo
    assert opening_kind(qo, has_client_cert=False) is ConnectionKind.QUICK_CONTROL

    qr = QuickReady(session_token=TOKEN_1, expires_in=300)
    assert parse_message(to_dict(qr)) == qr
    assert TOKEN_1 not in repr(qr)

    qdo = QuickDataOpen(transfer_id="f" * 32, file_index=0, resume_seq=1, session_token=TOKEN_1)
    assert parse_message(to_dict(qdo)) == qdo
    assert TOKEN_1 not in repr(qdo)
    assert opening_kind(qdo, has_client_cert=False) is ConnectionKind.QUICK_DATA

    # Không cho phép clipboard, chat hay swarm trên kênh nhận tạm.
    quick_allowed = allowed_types(ConnectionKind.QUICK_CONTROL)
    assert "clipboard" not in quick_allowed
    assert "chat_text" not in quick_allowed
    assert "swarm_join" not in quick_allowed
    assert "offer" in quick_allowed
    assert CAP_QUICK_RECV_V1 == "quick-recv-v1"


def test_mdns_txt_qrecv_flag():
    txt_off = build_txt(DEV_A, "May A", "windows", quick_receive=False)
    assert "qrecv" not in txt_off
    parsed_off = parse_txt({k.encode(): v.encode() for k, v in txt_off.items()})
    assert parsed_off.quick_receive is False

    txt_on = build_txt(DEV_A, "May A", "windows", quick_receive=True)
    assert txt_on["qrecv"] == "1"
    parsed_on = parse_txt({k.encode(): v.encode() for k, v in txt_on.items()})
    assert parsed_on.quick_receive is True


def test_quick_receive_gate_lifecycle_and_limits():
    gate = QuickReceiveGate()
    assert not gate.is_active(100.0)
    assert (
        gate.open_session(100.0, ip="10.0.0.2", remote_device_id=DEV_A, remote_name="A", token=TOKEN_1)
        is None
    )

    st = gate.enable(100.0, ttl=10.0, one_shot=True)
    assert st.active is True
    assert st.remaining_s == MIN_QUICK_TTL

    st2 = gate.extend(110.0, extra=5000.0)
    assert st2.remaining_s == MAX_QUICK_TTL

    s1 = gate.open_session(110.0, ip="10.0.0.2", remote_device_id=DEV_A, remote_name="A", token=TOKEN_1)
    assert s1 is not None
    assert s1.peer_id == quick_peer_id(DEV_A) == DEV_A

    # Trùng IP bị chặn theo giới hạn 1 phiên/IP
    assert (
        gate.open_session(110.0, ip="10.0.0.2", remote_device_id=DEV_B, remote_name="B", token=TOKEN_2)
        is None
    )

    s2 = gate.open_session(110.0, ip="10.0.0.3", remote_device_id=DEV_B, remote_name="B", token=TOKEN_2)
    assert s2 is not None
    assert MAX_CONCURRENT_QUICK_SESSIONS == 2

    # Vượt MAX_CONCURRENT_QUICK_SESSIONS
    assert (
        gate.open_session(110.0, ip="10.0.0.4", remote_device_id=DEV_C, remote_name="C", token=TOKEN_3)
        is None
    )

    # Kiểm tra token hằng thời gian
    assert gate.verify_data_token(115.0, TOKEN_1) is s1
    assert gate.verify_data_token(115.0, "0" * 64) is None

    # One-shot tự tắt sau khi 1 lượt truyền hoàn tất
    gate.on_transfer_started(s1.session_id, "t1")
    assert gate.on_transfer_finished(s1.session_id, "t1", succeeded=True) is True
    assert gate.is_active(116.0) is False


def test_quick_receive_gate_block_and_ttl_expiry():
    gate = QuickReceiveGate()
    gate.enable(1000.0, ttl=DEFAULT_QUICK_TTL, one_shot=False)
    gate.block_peer("10.0.0.9", DEV_A)
    assert (
        gate.open_session(1001.0, ip="10.0.0.9", remote_device_id=DEV_A, remote_name="A", token=TOKEN_1)
        is None
    )
    assert (
        gate.open_session(1001.0, ip="10.0.0.9", remote_device_id=DEV_B, remote_name="B", token=TOKEN_2)
        is None
    )
    assert gate.is_active(1000.0 + DEFAULT_QUICK_TTL + 0.1) is False
    assert short_quick_code("ab:cd:ef:12") == "ABCD"
