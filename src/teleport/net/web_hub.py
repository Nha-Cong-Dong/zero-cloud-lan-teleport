"""Điều phối mạng nội bộ Web (Web LAN Hub): định danh máy khách, ghép đôi và chuyển tiếp luồng RAM.

Cho phép nhiều máy tính/điện thoại trong cùng mạng nội bộ mở trình duyệt kết nối vào một máy chủ
ZCL Teleport duy nhất để nhìn thấy nhau, ghép đôi 2 chiều (mã xác nhận 6 chữ số), nhắn tin
văn bản và gửi/nhận tệp trực tiếp qua bộ nhớ RAM mà không ghi dữ liệu trung gian xuống ổ đĩa.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from teleport.core.filenames import sanitize_filename

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

log = logging.getLogger("teleport.net.web_hub")

SMALL_FILE_THRESHOLD = 10 * 1024 * 1024  # 10 MiB: tệp nhỏ đệm nhanh trong RAM
RAM_BUFFER_CAP_BYTES = 32 * 1024 * 1024  # 32 MiB trần bộ đệm RAM toàn máy chủ
RAM_BUFFER_TTL_SECONDS = 300.0  # 5 phút tự hủy bộ đệm chưa tải
STREAM_CHUNK_SIZE = 256 * 1024  # 256 KiB mỗi khung luồng
STREAM_QUEUE_MAXSIZE = 4  # tối đa ~1 MiB RAM đang chờ trên mỗi luồng
STREAM_RING_MAX_BYTES = 8 * 1024 * 1024  # 8 MiB trần vòng đệm cho phát 1→N trực tiếp
STREAM_SLOW_DROP_TIMEOUT = 15.0  # giây chờ máy chậm đọc trước khi ngắt khỏi vòng đệm nhóm
PAIR_REQUEST_TTL = 60.0  # giây hết hạn một yêu cầu ghép đôi giữa hai thiết bị trình duyệt
MAX_CONCURRENT_STREAMS = 3  # tối đa 3 luồng tệp lớn đồng thời chống nghẽn Wi-Fi
STREAM_WAIT_TIMEOUT = 30.0  # chờ bên kia kết nối luồng trước khi hủy

MAX_PEERS = 64
MAX_PEER_NAME_CHARS = 48
PEER_TEXT_MAX_BYTES = 64 * 1024  # 64 KiB
PEER_TEXT_RATE_WINDOW = 10.0
PEER_TEXT_RATE_MAX = 20


def sanitize_peer_name(raw_name: str, fallback: str) -> str:
    """Làm sạch tên hiển thị của máy khách trình duyệt."""
    cleaned_chars: list[str] = []
    for ch in unicodedata.normalize("NFC", raw_name or ""):
        cat = unicodedata.category(ch)
        if cat.startswith("C"):
            continue
        cleaned_chars.append(" " if ch.isspace() else ch)
    compact = " ".join("".join(cleaned_chars).split())
    if not compact:
        return fallback
    return compact[:MAX_PEER_NAME_CHARS].strip() or fallback


@dataclass
class WebPeer:
    """Thông tin một máy khách trình duyệt tham gia Web LAN Hub."""

    peer_id: str
    name: str
    client_ip: str
    connected_at: float
    writers: set[asyncio.StreamWriter] = field(default_factory=set)

    @property
    def is_online(self) -> bool:
        return bool(self.writers)


@dataclass
class PairRequest:
    """Yêu cầu ghép đôi 2 chiều giữa hai máy khách trình duyệt."""

    request_id: str
    from_peer: str
    to_peer: str
    code: str
    created_at: float


@dataclass
class RelayEntry:
    """Trạng thái một lượt chuyển tệp giữa hai máy khách đã ghép đôi."""

    relay_id: str
    from_peer: str
    to_peer: str
    filename: str
    size: int
    mode: Literal["buffer", "stream"]
    created_at: float
    # Cho chế độ đệm RAM tệp nhỏ
    data: bytes | None = None
    ready_event: asyncio.Event = field(default_factory=asyncio.Event)
    downloaded: bool = False
    ttl_task: asyncio.Task[None] | None = None
    # Cho chế độ luồng trực tiếp qua RAM (0 byte ra đĩa)
    queue: asyncio.Queue[bytes | None] = field(
        default_factory=lambda: asyncio.Queue(maxsize=STREAM_QUEUE_MAXSIZE)
    )
    download_started: asyncio.Event = field(default_factory=asyncio.Event)
    upload_started: bool = False
    upload_completed: bool = False
    download_completed: bool = False
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancelled: bool = False
    error: str | None = None


@dataclass
class _GroupDownloader:
    """Trạng thái đọc vòng đệm RAM của một máy nhận trong nhóm 1→N."""

    peer_id: str
    cursor: int = 0
    started: bool = False
    done: bool = False
    dropped: bool = False


@dataclass
class SwarmRelayGroup:
    """Phiên chuyển tiếp nhóm 1 tải lên -> N tải xuống chỉ giữ một bản trong RAM."""

    group_id: str
    from_peer: str
    to_peers: tuple[str, ...]
    filename: str
    size: int
    mode: Literal["buffer", "stream"]
    created_at: float
    pending_peers: set[str] = field(default_factory=set)
    data: bytes | None = None
    ttl_task: asyncio.Task[None] | None = None
    chunks: deque[tuple[int, bytes]] = field(default_factory=deque)
    next_index: int = 0
    ring_bytes: int = 0
    upload_started: bool = False
    upload_completed: bool = False
    upload_eof: bool = False
    ready_sent: bool = False
    downloaders: dict[str, _GroupDownloader] = field(default_factory=dict)
    data_event: asyncio.Event = field(default_factory=asyncio.Event)
    space_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancelled: bool = False
    error: str | None = None

    @property
    def base_index(self) -> int:
        return self.chunks[0][0] if self.chunks else self.next_index


class WebHubState:
    """Bộ điều phối trạng thái máy khách, ghép đôi và chuyển tiếp RAM của Web LAN Hub."""

    def __init__(
        self,
        *,
        small_file_threshold: int | None = None,
        ram_buffer_cap: int | None = None,
        ram_buffer_ttl: float | None = None,
        max_concurrent_streams: int | None = None,
        max_peers: int = MAX_PEERS,
        isolate_peers: bool = False,
    ) -> None:
        self._threshold_override = small_file_threshold
        self._ram_cap_override = ram_buffer_cap
        self._ram_ttl_override = ram_buffer_ttl
        self._max_peers = max(2, max_peers)
        self._isolate_peers = bool(isolate_peers)
        self._stream_limit = (
            max_concurrent_streams if max_concurrent_streams is not None else MAX_CONCURRENT_STREAMS
        )
        self._stream_semaphore = asyncio.Semaphore(max(1, self._stream_limit))
        self._upload_stream_semaphore = asyncio.Semaphore(max(1, self._stream_limit))

        self._peers: dict[str, WebPeer] = {}
        self._pair_requests: dict[str, PairRequest] = {}
        self._paired_edges: set[frozenset[str]] = set()
        self._relays: dict[str, RelayEntry] = {}
        self._groups: dict[str, SwarmRelayGroup] = {}
        self._text_rate: dict[str, list[float]] = {}
        self._text_seq: int = 0
        self._inflight_buffer_bytes: int = 0
        self._closed: bool = False

    def _effective_threshold(self) -> int:
        return self._threshold_override if self._threshold_override is not None else SMALL_FILE_THRESHOLD

    def _effective_ram_cap(self) -> int:
        return self._ram_cap_override if self._ram_cap_override is not None else RAM_BUFFER_CAP_BYTES

    def _effective_ram_ttl(self) -> float:
        return self._ram_ttl_override if self._ram_ttl_override is not None else RAM_BUFFER_TTL_SECONDS

    # ------------------------------------------------------------------
    # Quản lý máy khách & phát sự kiện SSE
    # ------------------------------------------------------------------

    @staticmethod
    def _default_peer_name(peer_id: str, client_ip: str) -> str:
        suffix = peer_id[:4].upper()
        if "." in client_ip:
            tail = client_ip.rsplit(".", 1)[-1]
            return f"Máy {tail} · {suffix}"
        return f"Thiết bị · {suffix}"

    def ensure_peer(
        self,
        peer_id: str,
        client_ip: str,
        name: str | None = None,
    ) -> WebPeer:
        """Tạo mới hoặc cập nhật thông tin máy khách trình duyệt."""
        existing = self._peers.get(peer_id)
        if existing is not None:
            existing.client_ip = client_ip
            if name is not None:
                existing.name = sanitize_peer_name(name, existing.name)
            return existing

        online_count = sum(1 for p in self._peers.values() if p.is_online)
        if online_count >= self._max_peers:
            # Dọn bớt các máy ngoại tuyến trước khi từ chối
            offline_ids = [pid for pid, p in self._peers.items() if not p.is_online]
            for pid in offline_ids:
                del self._peers[pid]
            if sum(1 for p in self._peers.values() if p.is_online) >= self._max_peers:
                raise RuntimeError("Đã đạt giới hạn số thiết bị trực tuyến trên Hub")

        fallback = self._default_peer_name(peer_id, client_ip)
        clean_name = sanitize_peer_name(name or "", fallback)
        peer = WebPeer(
            peer_id=peer_id,
            name=clean_name,
            client_ip=client_ip,
            connected_at=time.monotonic(),
        )
        self._peers[peer_id] = peer
        return peer

    def get_peer(self, peer_id: str) -> WebPeer | None:
        return self._peers.get(peer_id)

    def rename_peer(self, peer_id: str, client_ip: str, raw_name: str) -> WebPeer:
        """Đổi tên hiển thị của máy khách và phát cập nhật tới mọi máy khác."""
        peer = self.ensure_peer(peer_id, client_ip)
        peer.name = sanitize_peer_name(raw_name, peer.name)
        self.broadcast_peers()
        return peer

    def attach_sse(self, peer_id: str, client_ip: str, writer: asyncio.StreamWriter) -> WebPeer:
        """Gắn một luồng SSE mới vào máy khách và thông báo danh sách thiết bị."""
        peer = self.ensure_peer(peer_id, client_ip)
        peer.writers.add(writer)
        self.broadcast_peers(exclude_writer=writer)
        return peer

    def detach_sse(self, peer_id: str, writer: asyncio.StreamWriter) -> None:
        """Gỡ luồng SSE đã đóng; phát cập nhật và dọn relay/offer khi máy khách ngoại tuyến."""
        peer = self._peers.get(peer_id)
        if peer is None:
            return
        was_online = peer.is_online
        peer.writers.discard(writer)
        if was_online and not peer.is_online:
            # Hủy yêu cầu ghép đôi đang chờ liên quan tới máy vừa ngắt hết kết nối
            stale_reqs = [
                rid
                for rid, req in self._pair_requests.items()
                if req.from_peer == peer_id or req.to_peer == peer_id
            ]
            for rid in stale_reqs:
                del self._pair_requests[rid]
            # Dọn các offer/luồng relay gắn với máy vừa rời đi để không rò trạng thái
            for rid, entry in list(self._relays.items()):
                if entry.cancelled:
                    continue
                if entry.to_peer == peer_id or (
                    entry.from_peer == peer_id and (entry.mode == "stream" or entry.data is None)
                ):
                    with contextlib.suppress(Exception):
                        self.cancel_relay(rid, actor_peer=peer_id, reason="Thiết bị đã ngắt kết nối")
            for gid, grp in list(self._groups.items()):
                if grp.cancelled:
                    continue
                if grp.from_peer == peer_id and (grp.mode == "stream" or grp.data is None):
                    with contextlib.suppress(Exception):
                        self._cancel_group_relay(
                            gid, actor_peer=peer_id, reason="Thiết bị gửi đã ngắt kết nối"
                        )
                elif peer_id in grp.pending_peers:
                    with contextlib.suppress(Exception):
                        self._cancel_group_relay(
                            gid, actor_peer=peer_id, reason="Thiết bị nhận đã ngắt kết nối"
                        )
            self.broadcast_peers()

    def is_paired(self, peer_a: str, peer_b: str) -> bool:
        if not peer_a or not peer_b or peer_a == peer_b:
            return False
        return frozenset((peer_a, peer_b)) in self._paired_edges

    def list_online_peers(self) -> list[dict[str, Any]]:
        """Trả danh sách toàn bộ máy khách trình duyệt đang trực tuyến trên Hub."""
        peers = [p for p in self._peers.values() if p.is_online]
        peers.sort(key=lambda p: (p.connected_at, p.name.lower()))
        return [
            {
                "id": p.peer_id,
                "name": p.name,
                "ip": p.client_ip,
                "online": True,
            }
            for p in peers
        ]

    def list_peers_for(self, viewer_id: str) -> list[dict[str, Any]]:
        """Trả danh sách các máy khách trình duyệt khác đang trực tuyến đối với `viewer_id`."""
        if self._isolate_peers:
            return []
        peers = [p for p in self._peers.values() if p.peer_id != viewer_id and p.is_online]
        peers.sort(key=lambda p: (p.connected_at, p.name.lower()))

        result: list[dict[str, Any]] = []
        for p in peers:
            pending_out: dict[str, str] | None = None
            pending_in: dict[str, str] | None = None
            for req in self._pair_requests.values():
                if req.from_peer == viewer_id and req.to_peer == p.peer_id:
                    pending_out = {"request_id": req.request_id, "code": req.code}
                elif req.from_peer == p.peer_id and req.to_peer == viewer_id:
                    pending_in = {"request_id": req.request_id, "code": req.code}
            result.append(
                {
                    "id": p.peer_id,
                    "name": p.name,
                    "ip": p.client_ip,
                    "online": True,
                    "paired": self.is_paired(viewer_id, p.peer_id),
                    "pending_out": pending_out,
                    "pending_in": pending_in,
                }
            )
        return result

    def send_to_peer(
        self,
        peer_id: str,
        event: str,
        payload: dict[str, Any],
        *,
        exclude_writer: asyncio.StreamWriter | None = None,
    ) -> None:
        """Gửi sự kiện SSE tới riêng tất cả tab đang mở của `peer_id`."""
        peer = self._peers.get(peer_id)
        if peer is None or not peer.writers:
            return
        frame = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()
        dead: list[asyncio.StreamWriter] = []
        for writer in list(peer.writers):
            if writer is exclude_writer:
                continue
            if writer.is_closing():
                dead.append(writer)
                continue
            try:
                writer.write(frame)
            except Exception:
                dead.append(writer)
        for writer in dead:
            peer.writers.discard(writer)

    def broadcast_peers(self, *, exclude_writer: asyncio.StreamWriter | None = None) -> None:
        """Gửi danh sách thiết bị cập nhật (đã cá nhân hóa trạng thái ghép đôi) cho từng máy."""
        if self._isolate_peers:
            return
        for pid, peer in list(self._peers.items()):
            if not peer.writers:
                continue
            self.send_to_peer(
                pid,
                "peers",
                {"peers": self.list_peers_for(pid)},
                exclude_writer=exclude_writer,
            )

    # ------------------------------------------------------------------
    # Ghép đôi 2 chiều & nhắn tin văn bản giữa hai máy khách
    # ------------------------------------------------------------------

    def _prune_pair_requests(self) -> None:
        now = time.monotonic()
        expired = [
            rid for rid, req in self._pair_requests.items() if (now - req.created_at) >= PAIR_REQUEST_TTL
        ]
        for rid in expired:
            req = self._pair_requests.pop(rid, None)
            if req is not None:
                self.send_to_peer(
                    req.from_peer,
                    "pair_expired",
                    {"request_id": rid, "peer_id": req.to_peer},
                )
                self.send_to_peer(
                    req.to_peer,
                    "pair_expired",
                    {"request_id": rid, "peer_id": req.from_peer},
                )

    def create_pair_request(self, from_peer: str, to_peer: str) -> PairRequest:
        """Khởi tạo yêu cầu ghép đôi kèm mã đối chiếu 6 chữ số."""
        self._prune_pair_requests()
        if not from_peer or not to_peer or from_peer == to_peer:
            raise ValueError("Thiết bị đích không hợp lệ")
        src = self._peers.get(from_peer)
        dst = self._peers.get(to_peer)
        if src is None or dst is None or not dst.is_online:
            raise KeyError("Thiết bị đích hiện không trực tuyến")
        if self.is_paired(from_peer, to_peer):
            raise ValueError("Hai thiết bị đã ghép đôi từ trước")

        for existing in self._pair_requests.values():
            if existing.from_peer == from_peer and existing.to_peer == to_peer:
                return existing

        req = PairRequest(
            request_id=secrets.token_hex(8),
            from_peer=from_peer,
            to_peer=to_peer,
            code=f"{secrets.randbelow(1_000_000):06d}",
            created_at=time.monotonic(),
        )
        self._pair_requests[req.request_id] = req
        self.send_to_peer(
            to_peer,
            "pair_request",
            {
                "request_id": req.request_id,
                "from_id": from_peer,
                "from_name": src.name,
                "from_ip": src.client_ip,
                "code": req.code,
            },
        )
        self.broadcast_peers()
        return req

    def respond_pair_request(
        self,
        responder_peer: str,
        request_id: str,
        accept: bool,
    ) -> dict[str, Any]:
        """Chấp nhận hoặc từ chối một yêu cầu ghép đôi."""
        self._prune_pair_requests()
        req = self._pair_requests.get(request_id)
        if req is None:
            raise KeyError("Yêu cầu ghép đôi không tồn tại hoặc đã hết hạn")
        if req.to_peer != responder_peer:
            raise PermissionError("Không có quyền phản hồi yêu cầu này")

        del self._pair_requests[request_id]
        # Dọn luôn yêu cầu chiều ngược nếu có
        reverse_ids = [
            rid
            for rid, other in self._pair_requests.items()
            if other.from_peer == req.to_peer and other.to_peer == req.from_peer
        ]
        for rid in reverse_ids:
            del self._pair_requests[rid]

        if accept:
            self._paired_edges.add(frozenset((req.from_peer, req.to_peer)))

        self.send_to_peer(
            req.from_peer,
            "pair_updated",
            {"peer_id": req.to_peer, "paired": bool(accept), "rejected": not accept},
        )
        self.send_to_peer(
            req.to_peer,
            "pair_updated",
            {"peer_id": req.from_peer, "paired": bool(accept), "rejected": not accept},
        )
        self.broadcast_peers()
        return {"ok": True, "paired": bool(accept), "peer_id": req.from_peer}

    def cancel_pair_request(self, from_peer: str, request_id: str) -> dict[str, Any]:
        """Bên gửi chủ động hủy một yêu cầu ghép đôi đang chờ phản hồi."""
        self._prune_pair_requests()
        req = self._pair_requests.get(request_id)
        if req is None:
            raise KeyError("Yêu cầu ghép đôi không tồn tại hoặc đã hết hạn")
        if req.from_peer != from_peer:
            raise PermissionError("Không có quyền hủy yêu cầu ghép đôi này")
        del self._pair_requests[request_id]
        self.send_to_peer(
            req.to_peer,
            "pair_cancelled",
            {"request_id": request_id, "from_id": from_peer},
        )
        self.broadcast_peers()
        return {"ok": True, "request_id": request_id}

    def unpair(self, peer_a: str, peer_b: str) -> None:
        """Hủy ghép đôi giữa hai thiết bị và hủy các lượt truyền 1-1 lẫn nhóm đang dở giữa chúng."""
        self._paired_edges.discard(frozenset((peer_a, peer_b)))
        for relay_id, entry in list(self._relays.items()):
            if {entry.from_peer, entry.to_peer} == {peer_a, peer_b}:
                self.cancel_relay(relay_id, actor_peer=peer_a, reason="Đã hủy ghép đôi")
        for group_id, group in list(self._groups.items()):
            if group.from_peer == peer_a and peer_b in group.downloaders:
                self._cancel_group_relay(group_id, actor_peer=peer_b, reason="Đã hủy ghép đôi")
            elif group.from_peer == peer_b and peer_a in group.downloaders:
                self._cancel_group_relay(group_id, actor_peer=peer_a, reason="Đã hủy ghép đôi")
        self.send_to_peer(peer_a, "pair_updated", {"peer_id": peer_b, "paired": False})
        self.send_to_peer(peer_b, "pair_updated", {"peer_id": peer_a, "paired": False})
        self.broadcast_peers()

    def _check_text_rate(self, peer_id: str) -> bool:
        now = time.monotonic()
        cutoff = now - PEER_TEXT_RATE_WINDOW
        recent = [ts for ts in self._text_rate.get(peer_id, ()) if ts >= cutoff]
        if len(recent) >= PEER_TEXT_RATE_MAX:
            self._text_rate[peer_id] = recent
            return False
        recent.append(now)
        self._text_rate[peer_id] = recent
        return True

    def send_peer_text(self, from_peer: str, to_peer: str, text: str) -> dict[str, Any]:
        """Gửi tin nhắn văn bản trực tiếp tới một máy khách đã ghép đôi."""
        if not self.is_paired(from_peer, to_peer):
            raise PermissionError("Hai thiết bị chưa ghép đôi")
        if not self._check_text_rate(from_peer):
            raise RuntimeError("rate_limited")
        if not text.strip():
            raise ValueError("Nội dung tin nhắn rỗng")
        if len(text.encode("utf-8")) > PEER_TEXT_MAX_BYTES:
            raise OverflowError("Văn bản vượt quá giới hạn 64 KiB")

        src = self._peers.get(from_peer)
        self._text_seq += 1
        item: dict[str, Any] = {
            "id": self._text_seq,
            "from_id": from_peer,
            "to_id": to_peer,
            "from_name": src.name if src else "Thiết bị",
            "text": text,
            "ts": time.time(),
        }
        self.send_to_peer(from_peer, "peer_text", {"item": item})
        self.send_to_peer(to_peer, "peer_text", {"item": item})
        return item

    # ------------------------------------------------------------------
    # Chuyển tiếp tệp qua RAM (Đệm tệp nhỏ / Luồng trực tiếp 0 byte ra đĩa)
    # ------------------------------------------------------------------

    def _notify_group_space(self) -> None:
        """Đánh thức các luồng nhóm đang chờ ngân sách RAM tổng sau khi giải phóng bộ đệm."""
        for grp in self._groups.values():
            if not grp.cancelled and grp.mode == "stream":
                grp.space_event.set()

    def _prune_expired_buffers(self) -> None:
        now = time.monotonic()
        ttl = self._effective_ram_ttl()
        for relay_id, entry in list(self._relays.items()):
            if (now - entry.created_at) >= ttl and (
                entry.mode == "buffer" or (entry.mode == "stream" and not entry.download_started.is_set())
            ):
                self._discard_relay(relay_id)
        for gid, grp in list(self._groups.items()):
            if (now - grp.created_at) >= ttl and (
                (grp.mode == "buffer" and grp.pending_peers) or (grp.mode == "stream" and not grp.ready_sent)
            ):
                self._discard_group(gid)

    def reserve_buffer_bytes(self, n: int) -> bool:
        """Đặt chỗ `n` byte bộ đệm đang tải lên để tránh nhiều upload đồng thời vượt trần RAM."""
        if n <= 0:
            return True
        if self.current_buffered_bytes() + n > self._effective_ram_cap():
            return False
        self._inflight_buffer_bytes += n
        return True

    def release_buffer_bytes(self, n: int) -> None:
        """Trả lại số byte bộ đệm đã đặt chỗ khi upload kết thúc hoặc bị hủy."""
        if n > 0:
            self._inflight_buffer_bytes = max(0, self._inflight_buffer_bytes - n)
            self._notify_group_space()

    def current_buffered_bytes(self) -> int:
        """Tổng dung lượng RAM thực đang giữ (buffer đã lưu + đang tải lên + vòng đệm nhóm)."""
        total = self._inflight_buffer_bytes
        for entry in self._relays.values():
            if (
                entry.mode == "buffer"
                and not entry.cancelled
                and not entry.downloaded
                and entry.data is not None
            ):
                total += len(entry.data)
        for grp in self._groups.values():
            if grp.cancelled:
                continue
            if grp.mode == "buffer" and grp.pending_peers and grp.data is not None:
                total += len(grp.data)
            elif grp.mode == "stream":
                total += grp.ring_bytes
        return total

    def _planned_buffered_bytes(self) -> int:
        """Tổng RAM thực đang dùng cộng dung lượng dự kiến của các offer buffer chưa tải xong."""
        total = self.current_buffered_bytes()
        for entry in self._relays.values():
            if entry.mode == "buffer" and not entry.cancelled and not entry.downloaded and entry.data is None:
                total += entry.size
        for grp in self._groups.values():
            if not grp.cancelled and grp.mode == "buffer" and grp.pending_peers and grp.data is None:
                total += grp.size
        return total

    def create_offer(
        self,
        from_peer: str,
        to_peer: str,
        filename: str,
        size: int,
    ) -> RelayEntry:
        """Tạo phiên chuyển tiếp tệp sau khi kiểm tra quyền ghép đôi."""
        if not self.is_paired(from_peer, to_peer):
            raise PermissionError("Hai thiết bị chưa ghép đôi")
        dst = self._peers.get(to_peer)
        if dst is None or not dst.is_online:
            raise KeyError("Thiết bị nhận hiện không trực tuyến")
        if size < 0:
            raise ValueError("Kích thước file không hợp lệ")

        self._prune_expired_buffers()
        clean_name = sanitize_filename(filename or "file.bin")
        threshold = self._effective_threshold()
        ram_cap = self._effective_ram_cap()

        use_buffer = size <= threshold and (self._planned_buffered_bytes() + size) <= ram_cap
        mode: Literal["buffer", "stream"] = "buffer" if use_buffer else "stream"

        entry = RelayEntry(
            relay_id=secrets.token_hex(12),
            from_peer=from_peer,
            to_peer=to_peer,
            filename=clean_name,
            size=size,
            mode=mode,
            created_at=time.monotonic(),
        )
        self._relays[entry.relay_id] = entry

        src = self._peers.get(from_peer)
        offer_payload: dict[str, Any] = {
            "relay_id": entry.relay_id,
            "from_id": from_peer,
            "to_id": to_peer,
            "from_name": src.name if src else "Thiết bị",
            "filename": entry.filename,
            "size": entry.size,
            "mode": entry.mode,
        }
        self.send_to_peer(to_peer, "relay_offer", offer_payload)
        self.send_to_peer(from_peer, "relay_offer", offer_payload)
        return entry

    def get_relay(self, relay_id: str) -> RelayEntry | None:
        return self._relays.get(relay_id)

    def _discard_relay(self, relay_id: str) -> None:
        entry = self._relays.pop(relay_id, None)
        if entry is None:
            return
        entry.cancelled = True
        entry.cancel_event.set()
        entry.data = None
        if entry.ttl_task is not None and not entry.ttl_task.done():
            entry.ttl_task.cancel()
        self._drain_queue_with_sentinel(entry)
        self._notify_group_space()

    @staticmethod
    def _drain_queue_with_sentinel(entry: RelayEntry) -> None:
        while not entry.queue.empty():
            with contextlib.suppress(asyncio.QueueEmpty):
                entry.queue.get_nowait()
        with contextlib.suppress(asyncio.QueueFull):
            entry.queue.put_nowait(None)

    def cancel_relay(
        self,
        relay_id: str,
        *,
        actor_peer: str,
        reason: str = "Đã hủy",
    ) -> bool:
        """Hủy một lượt chuyển tệp đang chờ hoặc đang truyền."""
        entry = self._relays.get(relay_id)
        if entry is None:
            return self._cancel_group_relay(relay_id, actor_peer=actor_peer, reason=reason)
        if actor_peer not in (entry.from_peer, entry.to_peer):
            raise PermissionError("Không có quyền hủy lượt truyền này")
        entry.error = reason
        from_p = entry.from_peer
        to_p = entry.to_peer
        self._discard_relay(relay_id)
        payload = {"relay_id": relay_id, "reason": reason}
        self.send_to_peer(from_p, "relay_error", payload)
        self.send_to_peer(to_p, "relay_error", payload)
        return True

    def get_group(self, group_id: str) -> SwarmRelayGroup | None:
        return self._groups.get(group_id)

    def create_group_offer(
        self,
        from_peer: str,
        to_peers: Sequence[str],
        filename: str,
        size: int,
    ) -> SwarmRelayGroup:
        """Tạo phiên truyền nhóm 1→N sau khi kiểm tra từng máy nhận đều đã ghép đôi."""
        targets = list(to_peers)
        if not targets or len(set(targets)) != len(targets):
            raise ValueError("Danh sách thiết bị nhận không hợp lệ")
        for to_peer in targets:
            if to_peer == from_peer or not self.is_paired(from_peer, to_peer):
                raise PermissionError("Có thiết bị nhận chưa ghép đôi trực tiếp")
            dst = self._peers.get(to_peer)
            if dst is None or not dst.is_online:
                raise KeyError("Có thiết bị nhận hiện không trực tuyến")
        if size < 0:
            raise ValueError("Kích thước file không hợp lệ")

        self._prune_expired_buffers()
        clean_name = sanitize_filename(filename or "file.bin")
        threshold = self._effective_threshold()
        ram_cap = self._effective_ram_cap()
        use_buffer = size <= threshold and (self._planned_buffered_bytes() + size) <= ram_cap
        mode: Literal["buffer", "stream"] = "buffer" if use_buffer else "stream"

        gid = secrets.token_hex(12)
        group = SwarmRelayGroup(
            group_id=gid,
            from_peer=from_peer,
            to_peers=tuple(targets),
            filename=clean_name,
            size=size,
            mode=mode,
            created_at=time.monotonic(),
            pending_peers=set(targets),
            downloaders={pid: _GroupDownloader(peer_id=pid) for pid in targets},
        )
        self._groups[gid] = group

        src = self._peers.get(from_peer)
        from_name = src.name if src else "Thiết bị"
        for to_peer in targets:
            self.send_to_peer(
                to_peer,
                "relay_offer",
                {
                    "relay_id": gid,
                    "group_id": gid,
                    "from_id": from_peer,
                    "to_id": to_peer,
                    "to_ids": targets,
                    "from_name": from_name,
                    "filename": clean_name,
                    "size": size,
                    "mode": mode,
                },
            )
        self.send_to_peer(
            from_peer,
            "relay_offer",
            {
                "relay_id": gid,
                "group_id": gid,
                "from_id": from_peer,
                "to_id": targets[0],
                "to_ids": targets,
                "from_name": from_name,
                "filename": clean_name,
                "size": size,
                "mode": mode,
            },
        )
        return group

    def _discard_group(self, group_id: str) -> None:
        group = self._groups.pop(group_id, None)
        if group is None:
            return
        group.cancelled = True
        group.data = None
        group.chunks.clear()
        group.ring_bytes = 0
        if group.ttl_task is not None and not group.ttl_task.done():
            group.ttl_task.cancel()
        group.data_event.set()
        group.space_event.set()
        self._notify_group_space()

    def _cancel_group_relay(
        self,
        group_id: str,
        *,
        actor_peer: str,
        reason: str = "Đã hủy",
    ) -> bool:
        group = self._groups.get(group_id)
        if group is None:
            return False
        if actor_peer != group.from_peer and actor_peer not in group.downloaders:
            raise PermissionError("Không có quyền hủy lượt truyền nhóm này")
        if actor_peer == group.from_peer:
            group.error = reason
            peers = (group.from_peer, *group.to_peers)
            self._discard_group(group_id)
            payload = {"relay_id": group_id, "group_id": group_id, "reason": reason}
            for pid in peers:
                self.send_to_peer(pid, "relay_error", payload)
            return True

        dl = group.downloaders[actor_peer]
        dl.dropped = True
        group.pending_peers.discard(actor_peer)
        self.send_to_peer(
            actor_peer,
            "relay_error",
            {"relay_id": group_id, "group_id": group_id, "reason": reason},
        )
        group.data_event.set()
        group.space_event.set()
        self._notify_group_space()
        if not group.pending_peers:
            from_p = group.from_peer
            self._discard_group(group_id)
            self.send_to_peer(
                from_p,
                "relay_error",
                {"relay_id": group_id, "group_id": group_id, "reason": reason},
            )
        return True

    def store_group_buffered_upload(self, group_id: str, from_peer: str, data: bytes) -> SwarmRelayGroup:
        """Lưu đúng 1 bản dữ liệu tệp nhỏ vào RAM cho cả nhóm tải xuống."""
        self._prune_expired_buffers()
        group = self._groups.get(group_id)
        if group is None or group.cancelled:
            raise KeyError("Phiên chuyển tiếp nhóm không tồn tại hoặc đã bị hủy")
        if group.from_peer != from_peer:
            raise PermissionError("Không đúng thiết bị gửi")
        if group.mode != "buffer":
            raise ValueError("Phiên nhóm này dùng chế độ luồng vòng đệm")
        existing = len(group.data) if (group.data is not None and group.pending_peers) else 0
        if (self.current_buffered_bytes() - existing + len(data)) > self._effective_ram_cap():
            self._discard_group(group_id)
            raise MemoryError("Máy chủ đang bận, hãy thử gửi lại sau vài giây")

        group.data = data
        group.size = len(data)
        self._schedule_group_buffer_ttl(group)
        ready_payload = {
            "relay_id": group_id,
            "group_id": group_id,
            "mode": "buffer",
            "size": group.size,
            "filename": group.filename,
        }
        self.send_to_peer(group.from_peer, "relay_ready", ready_payload)
        for pid in group.to_peers:
            if not group.downloaders[pid].dropped:
                self.send_to_peer(pid, "relay_ready", ready_payload)
        return group

    def _schedule_group_buffer_ttl(self, group: SwarmRelayGroup) -> None:
        if group.ttl_task is not None and not group.ttl_task.done():
            group.ttl_task.cancel()
        ttl = self._effective_ram_ttl()

        async def _expire() -> None:
            try:
                await asyncio.sleep(ttl)
                if group.group_id in self._groups and group.pending_peers:
                    self._cancel_group_relay(
                        group.group_id,
                        actor_peer=group.from_peer,
                        reason="Hết thời gian chờ tải",
                    )
            except asyncio.CancelledError:
                pass

        with contextlib.suppress(RuntimeError):
            group.ttl_task = asyncio.create_task(_expire())

    def pop_group_buffered_download(self, group_id: str, to_peer: str) -> tuple[str, bytes]:
        """Trả dữ liệu RAM dùng chung cho từng máy nhận; giải phóng khi máy cuối tải xong."""
        group = self._groups.get(group_id)
        if group is None or group.cancelled:
            raise KeyError("Phiên chuyển tiếp nhóm không tồn tại hoặc đã bị hủy")
        dl = group.downloaders.get(to_peer)
        if dl is None:
            raise PermissionError("Không đúng thiết bị nhận")
        if dl.done or dl.dropped:
            raise ValueError("File đã tải xong hoặc phiên đã kết thúc")
        if group.mode != "buffer" or group.data is None:
            raise ValueError("File chưa sẵn sàng để tải về")

        filename = group.filename
        data = group.data
        dl.done = True
        group.pending_peers.discard(to_peer)
        done_payload = {"relay_id": group_id, "group_id": group_id, "bytes": len(data)}
        self.send_to_peer(to_peer, "relay_done", done_payload)
        done_count = sum(1 for d in group.downloaders.values() if d.done)
        self.send_to_peer(
            group.from_peer,
            "relay_group_progress",
            {
                "relay_id": group_id,
                "group_id": group_id,
                "done_count": done_count,
                "total_count": len(group.downloaders),
                "peer_id": to_peer,
            },
        )
        if not group.pending_peers:
            from_p = group.from_peer
            self._discard_group(group_id)
            self.send_to_peer(from_p, "relay_done", done_payload)
        return filename, data

    def _evict_consumed_group_chunks(self, group: SwarmRelayGroup) -> None:
        active = [d for d in group.downloaders.values() if not d.done and not d.dropped]
        if not active or not group.chunks:
            return
        min_cursor = min(d.cursor for d in active)
        while group.chunks and group.chunks[0][0] < min_cursor:
            _, chunk = group.chunks.popleft()
            group.ring_bytes -= len(chunk)

    def _drop_lagging_downloaders(self, group: SwarmRelayGroup) -> None:
        if not group.chunks:
            return
        oldest_idx = group.chunks[0][0]
        lagging = [
            d
            for d in group.downloaders.values()
            if not d.done and not d.dropped and (not d.started or d.cursor <= oldest_idx)
        ]
        for dl in lagging:
            dl.dropped = True
            group.pending_peers.discard(dl.peer_id)
            self.send_to_peer(
                dl.peer_id,
                "relay_error",
                {
                    "relay_id": group.group_id,
                    "group_id": group.group_id,
                    "error_code": "slow_connection",
                    "reoffer_available": True,
                    "from_id": group.from_peer,
                    "filename": group.filename,
                    "reason": "Kết nối tải quá chậm, vui lòng thử tải lại",
                },
            )
        if lagging:
            self._evict_consumed_group_chunks(group)
            if group.chunks and group.chunks[0][0] == oldest_idx:
                _, evicted = group.chunks.popleft()
                group.ring_bytes -= len(evicted)
            group.data_event.set()

    async def pump_group_stream_upload(
        self,
        group_id: str,
        from_peer: str,
        chunk_iter: AsyncIterator[bytes],
    ) -> int:
        """Nhận luồng tải lên một lần và đưa vào vòng đệm RAM chia sẻ cho N máy nhận."""
        group = self._groups.get(group_id)
        if group is None or group.cancelled:
            raise KeyError("Phiên chuyển tiếp nhóm không tồn tại hoặc đã bị hủy")
        if group.from_peer != from_peer:
            raise PermissionError("Không đúng thiết bị gửi")
        if group.mode != "stream":
            raise ValueError("Phiên nhóm này không ở chế độ luồng")
        if group.upload_started:
            raise ValueError("Luồng tải lên đã bắt đầu")
        group.upload_started = True
        ram_cap = self._effective_ram_cap()
        ring_cap = min(STREAM_RING_MAX_BYTES, max(STREAM_CHUNK_SIZE * 2, ram_cap))
        sent_total = 0

        await self._stream_semaphore.acquire()
        try:
            async for raw in chunk_iter:
                if not raw:
                    continue
                chunk = bytes(raw)
                if group.cancelled or self._closed or not group.pending_peers:
                    raise ConnectionAbortedError("Các bên nhận đã hủy hoặc ngắt kết nối")
                while (group.ring_bytes + len(chunk)) > ring_cap or (
                    self.current_buffered_bytes() + len(chunk)
                ) > self._effective_ram_cap():
                    self._prune_expired_buffers()
                    self._evict_consumed_group_chunks(group)
                    cur_cap = self._effective_ram_cap()
                    if (group.ring_bytes + len(chunk)) <= ring_cap and (
                        self.current_buffered_bytes() + len(chunk)
                    ) <= cur_cap:
                        break
                    group.space_event.clear()
                    try:
                        await asyncio.wait_for(
                            group.space_event.wait(),
                            timeout=STREAM_SLOW_DROP_TIMEOUT,
                        )
                    except TimeoutError:
                        self._drop_lagging_downloaders(group)
                        self._prune_expired_buffers()
                        if (
                            group.ring_bytes == 0
                            and (self.current_buffered_bytes() + len(chunk)) > self._effective_ram_cap()
                        ):
                            raise MemoryError("Bộ đệm RAM máy chủ đã đầy") from None
                    if group.cancelled or self._closed or not group.pending_peers:
                        raise ConnectionAbortedError("Không còn máy nhận nào trong phiên")
                    if (group.ring_bytes + len(chunk)) <= ring_cap and (
                        self.current_buffered_bytes() + len(chunk)
                    ) <= self._effective_ram_cap():
                        break
                group.chunks.append((group.next_index, chunk))
                group.next_index += 1
                group.ring_bytes += len(chunk)
                sent_total += len(chunk)
                group.data_event.set()

            if not group.cancelled and not self._closed:
                group.upload_eof = True
                group.upload_completed = True
                group.data_event.set()
            return sent_total
        except Exception as exc:
            if not group.cancelled and group.group_id in self._groups:
                self._cancel_group_relay(
                    group_id,
                    actor_peer=from_peer,
                    reason=f"Ngắt kết nối từ bên gửi: {exc}",
                )
            raise
        finally:
            self._stream_semaphore.release()

    async def serve_group_stream_download(
        self,
        group_id: str,
        to_peer: str,
        send_headers: Any,
        writer: asyncio.StreamWriter,
    ) -> int:
        """Phục vụ một máy nhận đọc trực tiếp từ vòng đệm RAM của phiên nhóm."""
        group = self._groups.get(group_id)
        if group is None or group.cancelled:
            raise KeyError("Phiên chuyển tiếp nhóm không tồn tại hoặc đã bị hủy")
        dl = group.downloaders.get(to_peer)
        if dl is None:
            raise PermissionError("Không đúng thiết bị nhận")
        if group.mode != "stream":
            raise ValueError("Phiên nhóm này không ở chế độ luồng")
        if dl.started or dl.dropped or dl.done:
            raise ValueError("Luồng tải xuống đã mở hoặc kết thúc")
        dl.started = True

        transferred = 0
        headers_sent = False
        try:
            if not group.ready_sent:
                group.ready_sent = True
                self.send_to_peer(
                    group.from_peer,
                    "relay_ready",
                    {
                        "relay_id": group_id,
                        "group_id": group_id,
                        "mode": "stream",
                        "filename": group.filename,
                    },
                )

            while True:
                if group.cancelled or self._closed or dl.dropped:
                    raise ConnectionAbortedError("Phiên tải xuống bị ngắt hoặc rớt do quá chậm")
                if dl.cursor < group.base_index:
                    dl.dropped = True
                    group.pending_peers.discard(to_peer)
                    self.send_to_peer(
                        to_peer,
                        "relay_error",
                        {
                            "relay_id": group_id,
                            "group_id": group_id,
                            "error_code": "slow_connection",
                            "reoffer_available": True,
                            "from_id": group.from_peer,
                            "filename": group.filename,
                            "reason": "Kết nối tải quá chậm, vui lòng thử tải lại",
                        },
                    )
                    raise ConnectionAbortedError("Kết nối nhận quá chậm, hãy thử lại")

                if dl.cursor < group.next_index:
                    chunk = group.chunks[dl.cursor - group.base_index][1]
                    if not headers_sent:
                        await send_headers(group.filename, group.size)
                        headers_sent = True
                    writer.write(chunk)
                    await writer.drain()
                    transferred += len(chunk)
                    dl.cursor += 1
                    self._evict_consumed_group_chunks(group)
                    group.space_event.set()
                    continue

                if group.upload_eof:
                    if not headers_sent:
                        await send_headers(group.filename, group.size)
                        headers_sent = True
                    break

                group.data_event.clear()
                if dl.cursor < group.next_index or group.upload_eof or group.cancelled or dl.dropped:
                    continue
                try:
                    await asyncio.wait_for(group.data_event.wait(), timeout=STREAM_WAIT_TIMEOUT)
                except TimeoutError as exc:
                    if headers_sent:
                        raise ConnectionAbortedError("Mất kết nối luồng từ bên gửi") from exc
                    raise

            dl.done = True
            group.pending_peers.discard(to_peer)
            done_payload = {"relay_id": group_id, "group_id": group_id, "bytes": transferred}
            self.send_to_peer(to_peer, "relay_done", done_payload)
            done_count = sum(1 for d in group.downloaders.values() if d.done)
            self.send_to_peer(
                group.from_peer,
                "relay_group_progress",
                {
                    "relay_id": group_id,
                    "group_id": group_id,
                    "done_count": done_count,
                    "total_count": len(group.downloaders),
                    "peer_id": to_peer,
                },
            )
            if not group.pending_peers:
                from_p = group.from_peer
                self._discard_group(group_id)
                self.send_to_peer(from_p, "relay_done", done_payload)
            return transferred
        except Exception:
            if not dl.done:
                dl.dropped = True
                group.pending_peers.discard(to_peer)
                group.space_event.set()
                if not group.cancelled and not group.pending_peers and group.group_id in self._groups:
                    self._cancel_group_relay(
                        group_id,
                        actor_peer=to_peer,
                        reason="Không còn máy nhận nào",
                    )
            if headers_sent:
                with contextlib.suppress(Exception):
                    writer.close()
            raise

    def request_reoffer(self, peer_id: str, target_sender: str, filename: str) -> dict[str, Any]:
        """Gửi yêu cầu xin gửi lại file tới máy gửi gốc (sau khi rớt luồng nhóm)."""
        if not self.is_paired(peer_id, target_sender):
            raise PermissionError("Chưa ghép đôi với thiết bị gửi")
        requester = self._peers.get(peer_id)
        self.send_to_peer(
            target_sender,
            "relay_reoffer_request",
            {
                "from_id": peer_id,
                "from_name": requester.name if requester is not None else peer_id[:8],
                "filename": filename,
            },
        )
        return {"ok": True}

    def store_buffered_upload(self, relay_id: str, from_peer: str, data: bytes) -> RelayEntry:
        """Lưu dữ liệu tệp nhỏ vào bộ đệm RAM và báo sẵn sàng tải về cho bên nhận."""
        self._prune_expired_buffers()
        entry = self._relays.get(relay_id)
        if entry is None or entry.cancelled:
            raise KeyError("Phiên chuyển tiếp không tồn tại hoặc đã bị hủy")
        if entry.from_peer != from_peer:
            raise PermissionError("Không đúng thiết bị gửi")
        if entry.mode != "buffer":
            raise ValueError("Phiên này dùng chế độ truyền luồng trực tiếp")

        existing = len(entry.data) if entry.data is not None else 0
        if (self.current_buffered_bytes() - existing + len(data)) > self._effective_ram_cap():
            self._discard_relay(relay_id)
            raise MemoryError("Máy chủ đang bận, hãy thử gửi lại sau vài giây")

        entry.data = data
        entry.size = len(data)
        entry.ready_event.set()
        self._schedule_buffer_ttl(entry)

        ready_payload = {
            "relay_id": entry.relay_id,
            "mode": "buffer",
            "size": entry.size,
            "filename": entry.filename,
        }
        self.send_to_peer(entry.to_peer, "relay_ready", ready_payload)
        self.send_to_peer(entry.from_peer, "relay_ready", ready_payload)
        return entry

    def _schedule_buffer_ttl(self, entry: RelayEntry) -> None:
        if entry.ttl_task is not None and not entry.ttl_task.done():
            entry.ttl_task.cancel()
        ttl = self._effective_ram_ttl()

        async def _expire() -> None:
            try:
                await asyncio.sleep(ttl)
                if entry.relay_id in self._relays and not entry.downloaded:
                    self.cancel_relay(
                        entry.relay_id,
                        actor_peer=entry.from_peer,
                        reason="Hết thời gian chờ tải",
                    )
            except asyncio.CancelledError:
                pass

        with contextlib.suppress(RuntimeError):
            entry.ttl_task = asyncio.create_task(_expire())

    def pop_buffered_download(self, relay_id: str, to_peer: str) -> tuple[str, bytes]:
        """Lấy dữ liệu tệp nhỏ từ RAM cho bên nhận và giải phóng bộ nhớ ngay."""
        entry = self._relays.get(relay_id)
        if entry is None or entry.cancelled:
            raise KeyError("Phiên chuyển tiếp không tồn tại hoặc đã bị hủy")
        if entry.to_peer != to_peer:
            raise PermissionError("Không đúng thiết bị nhận")
        if entry.mode != "buffer" or entry.data is None:
            raise ValueError("File chưa sẵn sàng để tải về")

        filename = entry.filename
        data = entry.data
        entry.downloaded = True
        entry.data = None
        from_p = entry.from_peer
        to_p = entry.to_peer
        self._discard_relay(relay_id)

        done_payload = {"relay_id": relay_id, "bytes": len(data)}
        self.send_to_peer(from_p, "relay_done", done_payload)
        self.send_to_peer(to_p, "relay_done", done_payload)
        return filename, data

    async def _put_queue_or_cancel(
        self,
        entry: RelayEntry,
        item: bytes | None,
        *,
        timeout: float = STREAM_WAIT_TIMEOUT,
    ) -> tuple[bool, bool]:
        """Đưa mảnh dữ liệu vào hàng đợi có áp lực ngược và giới hạn thời gian chờ.

        Trả về `(ok, timed_out)`.
        """
        if entry.cancelled or self._closed:
            return False, False
        put_task = asyncio.create_task(entry.queue.put(item))
        cancel_task = asyncio.create_task(entry.cancel_event.wait())
        done, pending = await asyncio.wait(
            {put_task, cancel_task},
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for p in pending:
            p.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await p
        if not done:
            return False, True
        if put_task in done:
            return not entry.cancelled, False
        return False, False

    async def _get_queue_or_cancel(
        self,
        entry: RelayEntry,
        timeout: float | None = None,
    ) -> tuple[bool, bytes | None]:
        """Đọc mảnh dữ liệu từ hàng đợi, trả `(ok, chunk)` (`ok=False` khi hủy/hết giờ)."""
        if entry.cancelled or self._closed:
            return False, None
        get_task = asyncio.create_task(entry.queue.get())
        cancel_task = asyncio.create_task(entry.cancel_event.wait())
        tasks: set[asyncio.Task[Any]] = {get_task, cancel_task}
        done, pending = await asyncio.wait(
            tasks,
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for p in pending:
            p.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await p
        if not done:
            # Hết giờ chờ (timeout)
            return False, None
        if cancel_task in done or entry.cancelled:
            return False, None
        return True, get_task.result()

    async def pump_stream_upload(
        self,
        relay_id: str,
        from_peer: str,
        chunk_iter: AsyncIterator[bytes],
    ) -> int:
        """Nhận các mảnh dữ liệu từ máy gửi và đẩy thẳng vào hàng đợi của máy nhận."""
        entry = self._relays.get(relay_id)
        if entry is None or entry.cancelled:
            raise KeyError("Phiên chuyển tiếp không tồn tại hoặc đã bị hủy")
        if entry.from_peer != from_peer:
            raise PermissionError("Không đúng thiết bị gửi")
        if entry.mode != "stream":
            raise ValueError("Phiên này không ở chế độ luồng")
        if entry.upload_started:
            raise ValueError("Luồng tải lên đã bắt đầu")
        entry.upload_started = True

        acquired = False
        sent_total = 0
        try:
            try:
                await asyncio.wait_for(
                    self._upload_stream_semaphore.acquire(),
                    timeout=STREAM_WAIT_TIMEOUT,
                )
                acquired = True
            except TimeoutError as exc:
                raise TimeoutError("Máy chủ đang bận nhiều luồng truyền, vui lòng thử lại") from exc

            async for chunk in chunk_iter:
                if not chunk:
                    continue
                if entry.cancelled or self._closed:
                    raise ConnectionAbortedError("Bên nhận đã hủy hoặc ngắt kết nối")
                ok, timed_out = await self._put_queue_or_cancel(entry, chunk, timeout=STREAM_WAIT_TIMEOUT)
                if not ok:
                    if timed_out:
                        raise TimeoutError("Hết thời gian chờ bên nhận tải dữ liệu")
                    raise ConnectionAbortedError("Bên nhận đã hủy hoặc ngắt kết nối")
                sent_total += len(chunk)

            if not entry.cancelled and not self._closed:
                ok_eof, timed_out_eof = await self._put_queue_or_cancel(
                    entry, None, timeout=STREAM_WAIT_TIMEOUT
                )
                if not ok_eof and timed_out_eof:
                    raise TimeoutError("Hết thời gian chờ bên nhận tải dữ liệu")
                entry.upload_completed = True
            return sent_total
        except Exception as exc:
            if not entry.cancelled:
                self.cancel_relay(
                    relay_id,
                    actor_peer=from_peer,
                    reason=f"Ngắt kết nối từ bên gửi: {exc}",
                )
            raise
        finally:
            if acquired:
                self._upload_stream_semaphore.release()

    async def serve_stream_download(
        self,
        relay_id: str,
        to_peer: str,
        send_headers: Any,
        writer: asyncio.StreamWriter,
    ) -> int:
        """Mở luồng tải về cho máy nhận: giữ slot Semaphore, báo máy gửi và bơm từng chunk RAM."""
        entry = self._relays.get(relay_id)
        if entry is None or entry.cancelled:
            raise KeyError("Phiên chuyển tiếp không tồn tại hoặc đã bị hủy")
        if entry.to_peer != to_peer:
            raise PermissionError("Không đúng thiết bị nhận")
        if entry.mode != "stream":
            raise ValueError("Phiên này không ở chế độ luồng")
        if entry.download_started.is_set():
            raise ValueError("Luồng tải xuống đã được mở")
        entry.download_started.set()

        acquired = False
        transferred = 0
        headers_sent = False
        try:
            await self._stream_semaphore.acquire()
            acquired = True
            if entry.cancelled or self._closed:
                raise ConnectionAbortedError("Phiên đã bị hủy trước khi truyền")

            # Báo cho trình duyệt máy gửi bắt đầu bơm dữ liệu qua POST /api/relay/upload/{id}
            self.send_to_peer(
                entry.from_peer,
                "relay_ready",
                {"relay_id": entry.relay_id, "mode": "stream", "filename": entry.filename},
            )

            # Chờ mảnh đầu tiên để đảm bảo máy gửi thực sự kết nối trước khi gửi HTTP 200
            ok, first_chunk = await self._get_queue_or_cancel(entry, timeout=STREAM_WAIT_TIMEOUT)
            if not ok:
                raise TimeoutError("Hết thời gian chờ máy gửi đẩy dữ liệu")

            await send_headers(entry.filename, entry.size)
            headers_sent = True

            chunk = first_chunk
            while chunk is not None:
                if entry.cancelled or self._closed:
                    raise ConnectionAbortedError("Phiên bị hủy giữa chừng")
                writer.write(chunk)
                await writer.drain()
                transferred += len(chunk)

                ok, chunk = await self._get_queue_or_cancel(entry, timeout=STREAM_WAIT_TIMEOUT)
                if not ok:
                    raise ConnectionAbortedError("Mất kết nối luồng từ bên gửi")

            entry.download_completed = True
            from_p = entry.from_peer
            to_p = entry.to_peer
            self._relays.pop(relay_id, None)
            done_payload = {"relay_id": relay_id, "bytes": transferred}
            self.send_to_peer(from_p, "relay_done", done_payload)
            self.send_to_peer(to_p, "relay_done", done_payload)
            return transferred
        except Exception as exc:
            if not entry.cancelled and entry.relay_id in self._relays:
                self.cancel_relay(
                    relay_id,
                    actor_peer=to_peer,
                    reason=str(exc) or "Luồng tải về bị gián đoạn",
                )
            if headers_sent:
                with contextlib.suppress(Exception):
                    writer.close()
            raise
        finally:
            if acquired:
                self._stream_semaphore.release()

    def cleanup_all(self) -> None:
        """Giải phóng toàn bộ bộ đệm RAM, luồng SSE và yêu cầu khi máy chủ dừng."""
        self._closed = True
        for relay_id in list(self._relays.keys()):
            self._discard_relay(relay_id)
        for group_id in list(self._groups.keys()):
            self._discard_group(group_id)
        self._pair_requests.clear()
        self._paired_edges.clear()
        for peer in self._peers.values():
            peer.writers.clear()
        self._peers.clear()
