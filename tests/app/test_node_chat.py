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
