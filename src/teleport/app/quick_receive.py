"""Điều phối chế độ nhận tạm thời một lần (`quick-recv-v1`) ở tầng `app`.

Quản lý vòng đời bật/tắt, hẹn giờ tự tắt TTL, kết nối điều khiển/dữ liệu tạm thời
(`QuickOpen` / `QuickReady` / `QuickDataOpen`) và gửi nhanh tới máy chưa ghép đôi đang
mở `qrecv=1`. Không bao giờ ghi vào `trusted.json`.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import os
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from teleport.core.messages import (
    CAP_QUICK_RECV_V1,
    Offer,
    OfferChunk,
    QuickDataOpen,
    QuickReady,
    Reject,
    RejectReason,
)
from teleport.core.quick_receive import (
    DEFAULT_QUICK_TTL,
    QuickReceiveGate,
    QuickReceiveStatus,
    QuickSession,
    quick_peer_id,
)
from teleport.core.transfer import Direction, TransferKey, TransferStatus
from teleport.net.connection import (
    OPENING_TIMEOUT,
    Connection,
    ControlChannel,
    open_quick_control,
)

if TYPE_CHECKING:
    from teleport.app.node import Node
    from teleport.app.transfers import TransferUpdate

log = logging.getLogger("teleport.app.quick_receive")


@dataclass(frozen=True, slots=True)
class QuickReceiveChanged:
    """Sự kiện báo giao diện/CLI khi trạng thái nhận tạm thời thay đổi."""

    status: QuickReceiveStatus


class QuickReceiveService:
    """Dịch vụ nhận và gửi tạm thời một lần gắn trên `Node`."""

    def __init__(
        self,
        node: Node,
        *,
        on_status_changed: Callable[[QuickReceiveStatus], None] | None = None,
    ) -> None:
        self._node = node
        self._gate = QuickReceiveGate()
        self._on_status_changed = on_status_changed
        self._timer: asyncio.TimerHandle | None = None
        self._incoming_conns: dict[str, tuple[int, Connection]] = {}
        self._outgoing_tasks: dict[str, tuple[int, Connection, asyncio.Task[None]]] = {}

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    def status(self) -> QuickReceiveStatus:
        return self._gate.status(self._now())

    def is_active(self) -> bool:
        return self._gate.is_active(self._now())

    def allows_anonymous(self) -> bool:
        """`Listener`: cho phép kết nối ẩn danh tới khi đang bật nhận tạm thời hoặc còn lượt truyền dở."""
        return self._gate.is_active(self._now()) or self._gate.has_active_transfers()

    def enable(
        self,
        *,
        ttl: float = DEFAULT_QUICK_TTL,
        one_shot: bool = True,
    ) -> QuickReceiveStatus:
        """Bật chế độ nhận tạm thời và quảng bá cờ `qrecv=1` qua mDNS."""
        now = self._now()
        st = self._gate.enable(now, ttl=ttl, one_shot=one_shot)
        self._schedule_timer(st.remaining_s)
        self._notify_and_readvertise(st)
        return st

    def extend(self, *, extra: float = DEFAULT_QUICK_TTL) -> QuickReceiveStatus:
        """Gia hạn thêm thời gian nhận tạm thời."""
        now = self._now()
        st = self._gate.extend(now, extra=extra)
        self._schedule_timer(st.remaining_s)
        self._notify_and_readvertise(st)
        return st

    def set_one_shot(self, one_shot: bool) -> QuickReceiveStatus:
        st = self._gate.set_one_shot(one_shot, self._now())
        self._emit_status(st)
        return st

    def disable(self, *, abort_active: bool = False) -> QuickReceiveStatus:
        """Tắt chế độ nhận tạm thời, bỏ cờ `qrecv=1`, đóng các phiên rảnh rỗi."""
        self._cancel_timer()
        sessions = self._gate.disable()
        for session in sessions:
            if abort_active or not session.active_transfers:
                entry = self._incoming_conns.get(session.session_id)
                if entry is not None:
                    entry[1].abort()
        st = self.status()
        self._notify_and_readvertise(st)
        return st

    def close(self) -> None:
        """Dọn dẹp toàn bộ phiên tạm khi `Node.close()`."""
        self._cancel_timer()
        self._gate.disable()
        for _cid, conn in list(self._incoming_conns.values()):
            conn.abort()
        self._incoming_conns.clear()
        for _cid, conn, task in list(self._outgoing_tasks.values()):
            conn.abort()
            task.cancel()
        self._outgoing_tasks.clear()

    def session_for_peer(self, peer_id: str) -> QuickSession | None:
        return self._gate.by_peer_id(peer_id)

    def reject_and_block(self, peer_id: str, transfer_id: str) -> None:
        """Từ chối lượt nhận tạm và chặn IP/máy gửi đó trong suốt phiên nhận tạm hiện tại."""
        session = self._gate.by_peer_id(peer_id)
        if session is not None:
            self._gate.block_peer(session.ip, session.remote_device_id)
        transfers = self._node._transfers
        if transfers is not None:
            with contextlib.suppress(Exception):
                transfers.decide(TransferKey(peer_id, Direction.RECEIVE, transfer_id), False)
        if session is not None:
            entry = self._incoming_conns.get(session.session_id)
            if entry is not None:
                entry[1].abort()

    # ---- Xử lý kết nối vào (phía máy nhận) -------------------------------------------------

    async def handle_incoming_control(self, conn: Connection) -> None:
        """Xử lý kết nối `QUICK_CONTROL` từ máy chưa ghép đôi (đồng bộ trước `await` đầu)."""
        transfers = self._node._transfers
        if self._node._closing or transfers is None:
            return
        remote_device_id = conn.peer.hello.device_id
        # Chặn tuyệt đối kẻ tấn công ẩn danh mạo danh `device_id` của chính máy này hoặc
        # thiết bị đã ghép đôi trong `TrustStore` (tránh chiếm kênh điều khiển hay quy tắc định tuyến).
        if (self._node._identity is not None and remote_device_id == self._node._identity.device_id) or (
            self._node._store is not None and self._node._store.get(remote_device_id) is not None
        ):
            log.warning(
                "%s: từ chối quick_open giả mạo device_id đã tồn tại (%s)",
                conn.peer.address,
                remote_device_id[:8],
            )
            conn.abort()
            return
        now = self._now()
        token = secrets.token_hex(32)
        # Cấp `peer_id` 32-hex nội bộ hoàn toàn biệt lập với `TrustStore` và `self._identity`.
        own_id = self._node._identity.device_id if self._node._identity is not None else ""
        isolated_peer_id = secrets.token_hex(16)
        while isolated_peer_id == own_id or (
            self._node._store is not None and self._node._store.get(isolated_peer_id) is not None
        ):
            isolated_peer_id = secrets.token_hex(16)
        session = self._gate.open_session(
            now,
            ip=conn.peer.address,
            remote_device_id=remote_device_id,
            remote_name=conn.peer.hello.name,
            token=token,
            peer_id=isolated_peer_id,
        )
        if session is None:
            log.debug("%s: từ chối quick_open (không bật hoặc quá giới hạn)", conn.peer.address)
            return

        conn_id = self._node._new_conn_id()
        self._incoming_conns[session.session_id] = (conn_id, conn)
        peer_id = session.peer_id
        transfers.register_quick_peer_name(peer_id, session.remote_name)
        self._emit_status(self.status())
        try:
            st = self._gate.status(self._now())
            expires_in = max(1, min(3600, int(st.remaining_s) or 1))
            await conn.send(QuickReady(session_token=session.token, expires_in=expires_in))
            channel = ControlChannel(conn)
            channel.set_active_mode(lambda: transfers.has_active_for(peer_id))
            transfers.control_up(peer_id, conn_id, conn, client=False)
            try:
                on_msg = functools.partial(self._on_quick_message, transfers, peer_id, conn_id)
                await channel.run(on_msg)
            finally:
                transfers.control_lost(peer_id, conn_id)
        except Exception as e:
            log.debug("phiên nhận tạm %s kết thúc: %s", session.session_id, type(e).__name__)
        finally:
            self._incoming_conns.pop(session.session_id, None)
            self._gate.close_session(session.session_id)
            transfers.unregister_quick_peer(peer_id)
            self._emit_status(self.status())

    async def handle_incoming_data(self, conn: Connection) -> None:
        """Xử lý kết nối `QUICK_DATA` (đối chiếu `session_token` hằng thời gian trước `await`)."""
        transfers = self._node._transfers
        opening = conn.opening
        if self._node._closing or transfers is None or not isinstance(opening, QuickDataOpen):
            conn.abort()
            return
        session = self._gate.verify_data_token(self._now(), opening.session_token)
        if session is None:
            log.debug("%s: từ chối quick_data_open (token không hợp lệ hoặc hết hạn)", conn.peer.address)
            conn.abort()
            return
        await transfers.serve_quick_data(conn, session.peer_id, opening)

    def _on_quick_message(self, transfers: object, peer_id: str, conn_id: int, msg: object) -> None:
        from teleport.app.transfers import TransferManager

        assert isinstance(transfers, TransferManager)
        # Nếu chế độ nhận tạm đã tắt / hết TTL / one_shot đã kích hoạt, chặn mọi `Offer` mới!
        if isinstance(msg, Offer | OfferChunk):
            session = self._gate.by_peer_id(peer_id)
            if session is not None and not self._gate.is_active(self._now()):
                log.debug("từ chối offer mới trên phiên nhận tạm %s sau khi đã tắt", session.session_id)
                entry = self._incoming_conns.get(session.session_id)
                if entry is not None:
                    if isinstance(msg, Offer) and msg.manifest_chunks is None:
                        self._node._spawn(
                            self._send_reject_and_maybe_close(entry[1], session, msg.transfer_id),
                            f"quick-reject-{session.session_id}",
                        )
                    else:
                        entry[1].abort()
                return
        transfers.on_message(peer_id, conn_id, msg)

    async def _send_reject_and_maybe_close(
        self, conn: Connection, session: QuickSession, transfer_id: str
    ) -> None:
        with contextlib.suppress(Exception):
            await conn.send(Reject(transfer_id, RejectReason.NOT_RECEIVING))
        if not session.active_transfers:
            conn.abort()

    # ---- Gửi nhanh tới máy chưa ghép đôi (phía máy gửi) ------------------------------------

    async def send_quick(
        self,
        addresses: Sequence[str],
        port: int,
        remote_device_id: str,
        paths: Sequence[str | os.PathLike[str]],
        *,
        remote_name: str | None = None,
        allow_dirs: bool = False,
        base_dir: Path | None = None,
        exclude_project_junk: bool = False,
        zip_bundle: bool = False,
    ) -> TransferKey:
        """Mở phiên gửi tạm thời tới máy chưa ghép đôi đang bật `qrecv=1` và gửi tệp."""
        transfers = self._node._transfers
        if self._node._closing or transfers is None or self._node._hello is None:
            raise RuntimeError("node chưa chạy hoặc đang đóng")
        if remote_device_id == self._node._identity.device_id:  # type: ignore[union-attr]
            raise ValueError("không gửi file cho chính máy này")

        conn = await open_quick_control(addresses, port, self._node._hello)
        try:
            if CAP_QUICK_RECV_V1 not in conn.peer.hello.capabilities:
                raise RuntimeError("máy đích không hỗ trợ chế độ nhận tạm thời")
            if conn.peer.cert is None:
                raise RuntimeError("máy đích không cung cấp chứng chỉ TLS")
            if conn.peer.hello.device_id != remote_device_id or conn.peer.cert.device_id != remote_device_id:
                raise RuntimeError("danh tính máy đích không khớp thiết bị đã chọn")
            async with asyncio.timeout(OPENING_TIMEOUT):
                msg = await conn.receive()
            if not isinstance(msg, QuickReady):
                raise RuntimeError("máy đích không mở chế độ nhận tạm thời")
        except BaseException:
            conn.abort()
            raise

        peer_id = quick_peer_id(conn.peer.hello.device_id)
        conn_id = self._node._new_conn_id()
        # Hủy kết nối tạm cũ tới cùng máy đích nếu còn sót.
        old = self._outgoing_tasks.pop(peer_id, None)
        if old is not None:
            old[1].abort()
            old[2].cancel()

        transfers.register_quick_peer_name(peer_id, remote_name or conn.peer.hello.name)
        transfers.register_quick_target(peer_id, conn.peer.cert.fingerprint, msg.session_token)
        transfers.control_up(peer_id, conn_id, conn, client=True)

        async def _run_outgoing() -> None:
            channel = ControlChannel(conn)
            channel.set_active_mode(lambda: transfers.has_active_for(peer_id))
            try:
                on_msg = functools.partial(self._on_quick_message, transfers, peer_id, conn_id)
                await channel.run(on_msg)
            except Exception:
                log.debug("kênh gửi tạm tới %s kết thúc", peer_id[:14], exc_info=True)
            finally:
                cur = self._outgoing_tasks.get(peer_id)
                if cur is not None and cur[0] == conn_id:
                    self._outgoing_tasks.pop(peer_id, None)
                transfers.control_lost(peer_id, conn_id)
                transfers.unregister_quick_peer(peer_id)
                with contextlib.suppress(Exception):
                    await conn.close()

        task = asyncio.create_task(_run_outgoing(), name=f"quick-send-{peer_id[:14]}")
        self._outgoing_tasks[peer_id] = (conn_id, conn, task)
        try:
            return await transfers.send(
                peer_id,
                paths,
                allow_dirs=allow_dirs,
                base_dir=base_dir,
                use_delta=False,
                exclude_project_junk=exclude_project_junk,
                zip_bundle=zip_bundle,
            )
        except BaseException:
            conn.abort()
            raise

    # ---- Theo dõi sự kiện lượt truyền (one-shot auto-disable & dọn kết nối gửi) -----------

    def on_transfer_event(self, event: TransferUpdate) -> None:
        from teleport.app.transfers import (
            OfferReceived,
            TransferFinished,
            TransferResult,
            TransferStatusChanged,
        )

        if isinstance(event, OfferReceived):
            key = event.key
        elif isinstance(event, (TransferStatusChanged, TransferFinished)):
            key = event.info.key
        else:
            return
        peer_id = key.device_id
        session = self._gate.by_peer_id(peer_id)
        out = self._outgoing_tasks.get(peer_id)
        if session is None and out is None:
            return
        if isinstance(event, OfferReceived):
            if session is not None:
                self._gate.on_transfer_started(session.session_id, key.transfer_id)
        elif isinstance(event, TransferStatusChanged):
            if session is not None and event.info.status in (
                TransferStatus.TRANSFERRING,
                TransferStatus.QUEUED,
                TransferStatus.WAITING,
                TransferStatus.VERIFYING,
            ):
                self._gate.on_transfer_started(session.session_id, key.transfer_id)
        elif isinstance(event, TransferFinished):
            succeeded = event.result is TransferResult.DONE
            if session is not None:
                auto_disabled = self._gate.on_transfer_finished(
                    session.session_id,
                    key.transfer_id,
                    succeeded=succeeded,
                )
                if auto_disabled:
                    self._cancel_timer()
                    self._notify_and_readvertise(self.status())
                # Đóng sạch socket `QUICK_CONTROL` ngay khi hết lượt đang chạy và chế độ đã tắt.
                if (auto_disabled or not self._gate.is_active(self._now())) and not session.active_transfers:
                    entry = self._incoming_conns.get(session.session_id)
                    if entry is not None:
                        self._node._spawn(entry[1].close(), f"quick-recv-close-{session.session_id}")
            # Đóng kết nối gửi tạm sau khi lượt gửi kết thúc.
            out = self._outgoing_tasks.get(peer_id)
            if out is not None and (
                self._node._transfers is None or not self._node._transfers.has_active_for(peer_id)
            ):
                self._node._spawn(out[1].close(), f"quick-send-close-{peer_id[:14]}")

    # ---- Nội bộ: hẹn giờ & quảng bá mDNS --------------------------------------------------

    def _schedule_timer(self, delay_s: float) -> None:
        self._cancel_timer()
        if delay_s <= 0:
            return
        loop = asyncio.get_running_loop()
        self._timer = loop.call_later(delay_s, self._on_timeout)

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_timeout(self) -> None:
        self._timer = None
        if not self._gate.is_active(self._now()):
            self.disable(abort_active=False)

    def _emit_status(self, st: QuickReceiveStatus) -> None:
        if self._on_status_changed is not None:
            try:
                self._on_status_changed(st)
            except Exception:
                log.exception("lỗi trong callback on_quick_receive_changed")

    def _notify_and_readvertise(self, st: QuickReceiveStatus) -> None:
        self._emit_status(st)
        if not self._node._closing and self._node._mdns is not None:
            self._node._spawn(self._node._readvertise(), "quick-recv-mdns")
