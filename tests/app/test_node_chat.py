"""Kiểm thử gửi và nhận tin nhắn văn bản trực tiếp giữa hai `Node` đã ghép đôi."""

from __future__ import annotations

import pytest
from support import wait_until

from teleport.app.node import ChatTextReceived
from teleport.core.messages import MAX_CHAT_TEXT_BYTES

pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("no_leaks"),
    pytest.mark.filterwarnings("error::ResourceWarning"),
    pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning"),
]


async def test_paired_nodes_send_and_receive_chat_text_without_clipboard_sync(
    node_factory, trust_each_other
) -> None:
    events_a: list = []
    events_b: list = []
    trust_each_other("A", "B", name_a="May-A", name_b="May-B")
    node_a = await node_factory("A", node_kwargs={"on_event": events_a.append})
    node_b = await node_factory("B", node_kwargs={"on_event": events_b.append})

    # Đồng bộ clipboard mặc định Tắt ở cả hai đầu, nhưng send_chat_text vẫn gửi được.
    assert not node_a.device_settings(node_b.id).clipboard
    assert not node_b.device_settings(node_a.id).clipboard

    # Khi chưa kết nối điều khiển -> trả None
    assert await node_a.send_chat_text(node_b.id, "Tin lúc ngoại tuyến") is None

    # Dữ liệu không hợp lệ -> ValueError
    with pytest.raises(ValueError):
        await node_a.send_chat_text(node_b.id, "")
    with pytest.raises(ValueError):
        await node_a.send_chat_text(node_b.id, "x" * (MAX_CHAT_TEXT_BYTES + 1))

    node_a.connect_hint(node_b.id, ["127.0.0.1"], node_b.port)
    await wait_until(
        lambda: node_b.id in node_a.connected_devices() and node_a.id in node_b.connected_devices(),
        10,
        "hai máy chưa nối kênh điều khiển",
    )

    msg_id = await node_a.send_chat_text(node_b.id, "Chào B, gửi thử tin trực tiếp!")
    assert isinstance(msg_id, str) and len(msg_id) == 32

    await wait_until(
        lambda: any(isinstance(e, ChatTextReceived) for e in events_b),
        5,
        "máy B chưa nhận được ChatTextReceived",
    )
    received = [e for e in events_b if isinstance(e, ChatTextReceived)]
    assert len(received) == 1
    assert received[0].device_id == node_a.id
    assert received[0].msg_id == msg_id
    assert received[0].text == "Chào B, gửi thử tin trực tiếp!"
    assert "Chào B" not in repr(received[0])

    # Lịch sử chat được ghi nhận ở cả hai phía
    assert len(node_a.chat_history(node_b.id)) == 1
    assert len(node_b.chat_history(node_a.id)) == 1


async def test_offline_chat_queue_flushes_on_connect_and_persists(node_factory, trust_each_other) -> None:
    events_a: list = []
    events_b: list = []
    trust_each_other("A", "B", name_a="May-A", name_b="May-B")
    node_a = await node_factory("A", node_kwargs={"on_event": events_a.append})
    node_b = await node_factory("B", node_kwargs={"on_event": events_b.append})

    # Xếp hàng khi ngoại tuyến
    queued_id = await node_a.send_chat_text(node_b.id, "Tin nhắn xếp hàng", queue_if_offline=True)
    assert isinstance(queued_id, str) and len(queued_id) == 32
    hist = node_a.chat_history(node_b.id)
    assert len(hist) == 1 and hist[0].status == "queued"

    # Ghi nhớ ghim & biệt danh cục bộ
    assert node_a.set_device_pinned(node_b.id, True) is True
    assert node_a.set_device_nickname(node_b.id, "Máy làm việc") == "Máy làm việc"
    ds = node_a.device_settings(node_b.id)
    assert ds.pinned is True and ds.nickname == "Máy làm việc"

    # Khi kết nối -> tự xả hàng chờ
    node_a.connect_hint(node_b.id, ["127.0.0.1"], node_b.port)
    await wait_until(
        lambda: any(isinstance(e, ChatTextReceived) and e.msg_id == queued_id for e in events_b),
        10,
        "máy B chưa nhận được tin nhắn đã xếp hàng",
    )
    await wait_until(
        lambda: node_a.chat_history(node_b.id)[0].status == "sent",
        5,
        "trạng thái tin nhắn chưa chuyển sang sent",
    )

    # Khởi động lại node A -> lịch sử chat vẫn còn trên đĩa
    await node_a.close()
    node_a2 = await node_factory("A")
    reloaded = node_a2.chat_history(node_b.id)
    assert len(reloaded) == 1
    assert reloaded[0].msg_id == queued_id
    assert reloaded[0].text == "Tin nhắn xếp hàng"
    assert reloaded[0].status == "sent"
    assert node_a2.device_settings(node_b.id).pinned is True
    assert node_a2.device_settings(node_b.id).nickname == "Máy làm việc"

    node_a2.clear_chat_history(node_b.id)
    assert node_a2.chat_history(node_b.id) == ()
