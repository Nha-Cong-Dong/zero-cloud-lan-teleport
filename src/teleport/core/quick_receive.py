"""Máy trạng thái sans-IO cho chế độ nhận tạm thời một lần (`quick-recv-v1`).

Cho phép hai máy đã cài ZCL Teleport gửi nhanh tệp mà không cần ghép đôi vĩnh viễn và
không ghi vào `trusted.json`. Mọi trạng thái chỉ tồn tại trong RAM, tự tắt khi hết giờ
hoặc ngay sau khi hoàn tất 1 lượt nhận (khi `one_shot=True`).
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass

DEFAULT_QUICK_TTL = 300.0  # 5 phút
MIN_QUICK_TTL = 30.0
MAX_QUICK_TTL = 1800.0  # tối đa 30 phút
MAX_CONCURRENT_QUICK_SESSIONS = 2
MAX_QUICK_SESSIONS_PER_IP = 1
QUICK_PEER_PREFIX = "quick:"


def quick_peer_id(remote_device_id: str) -> str:
    """Định danh peer dùng trong `TransferEngine` (giữ nguyên 32 ký tự hex chuẩn của máy kia)."""
    return remote_device_id


def is_quick_peer_id(peer_id: str) -> bool:
    """Kiểm tra nhanh chuỗi có prefix cũ hay không (giữ tương thích nội bộ)."""
    return peer_id.startswith(QUICK_PEER_PREFIX)


def short_quick_code(fingerprint: str) -> str:
    """Mã nhận diện ngắn 4 ký tự in hoa từ fingerprint để đối chiếu nhanh bằng mắt."""
    cleaned = fingerprint.replace(":", "").strip().upper()
    return cleaned[:4] if len(cleaned) >= 4 else cleaned


@dataclass(frozen=True, slots=True)
class QuickReceiveStatus:
    """Ảnh chụp trạng thái chế độ nhận tạm thời tại thời điểm `now`."""

    active: bool
    expires_at: float | None
    remaining_s: float
    one_shot: bool
    active_sessions: int


@dataclass(slots=True)
class QuickSession:
    """Một phiên nhận tạm thời đang mở trong RAM (không bao giờ lưu xuống đĩa)."""

    session_id: str
    peer_id: str
    remote_device_id: str
    remote_name: str
    ip: str
    token: str
    created_at: float
    active_transfers: set[str]


class QuickReceiveGate:
    """Luật bật/tắt, giới hạn chống spam và thu hồi phiên cho chế độ nhận tạm thời."""

    def __init__(self) -> None:
        self._active: bool = False
        self._expires_at: float = 0.0
        self._one_shot: bool = True
        self._sessions: dict[str, QuickSession] = {}
        self._blocked_ips: set[str] = set()
        self._blocked_devices: set[str] = set()
        self._seq: int = 0

    def enable(
        self,
        now: float,
        *,
        ttl: float = DEFAULT_QUICK_TTL,
        one_shot: bool = True,
    ) -> QuickReceiveStatus:
        """Bật chế độ nhận tạm thời trong `ttl` giây (kẹp trong [MIN_QUICK_TTL, MAX_QUICK_TTL])."""
        clamped = max(MIN_QUICK_TTL, min(MAX_QUICK_TTL, float(ttl)))
        self._active = True
        self._expires_at = now + clamped
        self._one_shot = bool(one_shot)
        self._blocked_ips.clear()
        self._blocked_devices.clear()
        return self.status(now)

    def extend(self, now: float, *, extra: float = DEFAULT_QUICK_TTL) -> QuickReceiveStatus:
        """Gia hạn thêm `extra` giây nếu đang bật; tổng thời gian còn lại tối đa `MAX_QUICK_TTL`."""
        if not self.is_active(now):
            return self.status(now)
        remaining = max(0.0, self._expires_at - now)
        new_remaining = min(MAX_QUICK_TTL, remaining + max(0.0, float(extra)))
        self._expires_at = now + new_remaining
        return self.status(now)

    def set_one_shot(self, one_shot: bool, now: float) -> QuickReceiveStatus:
        """Đổi cờ tự tắt sau 1 lượt khi đang bật."""
        self._one_shot = bool(one_shot)
        return self.status(now)

    def disable(self) -> list[QuickSession]:
        """Tắt chế độ nhận tạm thời và trả về danh sách phiên đang tồn tại để tầng app dọn."""
        self._active = False
        self._expires_at = 0.0
        self._blocked_ips.clear()
        self._blocked_devices.clear()
        return list(self._sessions.values())

    def is_active(self, now: float) -> bool:
        """Trả True nếu chế độ đang bật và chưa quá hạn; quá hạn thì tự tắt ngay."""
        if not self._active:
            return False
        if now >= self._expires_at:
            self._active = False
            self._expires_at = 0.0
            self._blocked_ips.clear()
            self._blocked_devices.clear()
            return False
        return True

    def status(self, now: float) -> QuickReceiveStatus:
        active = self.is_active(now)
        remaining = max(0.0, self._expires_at - now) if active else 0.0
        return QuickReceiveStatus(
            active=active,
            expires_at=self._expires_at if active else None,
            remaining_s=remaining,
            one_shot=self._one_shot,
            active_sessions=len(self._sessions),
        )

    def open_session(
        self,
        now: float,
        *,
        ip: str,
        remote_device_id: str,
        remote_name: str,
        token: str,
        peer_id: str | None = None,
    ) -> QuickSession | None:
        """Xét mở phiên gửi tạm mới từ một máy chưa ghép đôi. Từ chối → None."""
        if not self.is_active(now):
            return None
        if ip in self._blocked_ips or remote_device_id in self._blocked_devices:
            return None
        if len(self._sessions) >= MAX_CONCURRENT_QUICK_SESSIONS:
            return None
        same_ip = sum(1 for s in self._sessions.values() if s.ip == ip)
        if same_ip >= MAX_QUICK_SESSIONS_PER_IP:
            return None
        if any(s.remote_device_id == remote_device_id for s in self._sessions.values()):
            return None
        resolved_peer_id = quick_peer_id(remote_device_id) if peer_id is None else peer_id
        if any(s.peer_id == resolved_peer_id for s in self._sessions.values()):
            return None
        self._seq += 1
        session_id = f"qs-{self._seq}"
        session = QuickSession(
            session_id=session_id,
            peer_id=resolved_peer_id,
            remote_device_id=remote_device_id,
            remote_name=remote_name,
            ip=ip,
            token=token,
            created_at=now,
            active_transfers=set(),
        )
        self._sessions[session_id] = session
        return session

    def has_active_transfers(self) -> bool:
        """True nếu còn bất kỳ phiên tạm nào có lượt truyền đang chạy dở."""
        return any(bool(s.active_transfers) for s in self._sessions.values())

    def verify_data_token(self, now: float, token: str) -> QuickSession | None:
        """Đối chiếu `session_token` hằng thời gian cho kết nối `quick_data_open`.

        Vẫn cho phép mở kênh dữ liệu của phiên đã có lượt truyền đang chạy ngay cả khi
        chế độ vừa hết hạn/tắt (để lượt đang truyền dở không bị đứt ngang).
        """
        matched: QuickSession | None = None
        for session in self._sessions.values():
            if hmac.compare_digest(session.token, token):
                matched = session
        if matched is None:
            return None
        if self.is_active(now) or bool(matched.active_transfers):
            return matched
        return None

    def get_session(self, session_id: str) -> QuickSession | None:
        return self._sessions.get(session_id)

    def by_peer_id(self, peer_id: str) -> QuickSession | None:
        for session in self._sessions.values():
            if session.peer_id == peer_id:
                return session
        return None

    def close_session(self, session_id: str) -> QuickSession | None:
        return self._sessions.pop(session_id, None)

    def block_peer(self, ip: str, remote_device_id: str) -> None:
        """Chặn IP và `device_id` này trong suốt phần còn lại của phiên nhận tạm hiện tại."""
        if self._active:
            self._blocked_ips.add(ip)
            self._blocked_devices.add(remote_device_id)

    def on_transfer_started(self, session_id: str, transfer_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is not None:
            session.active_transfers.add(transfer_id)

    def on_transfer_finished(self, session_id: str, transfer_id: str, *, succeeded: bool) -> bool:
        """Ghi nhận lượt truyền kết thúc. Trả True nếu `one_shot` kích hoạt tự tắt chế độ."""
        session = self._sessions.get(session_id)
        if session is not None:
            session.active_transfers.discard(transfer_id)
        if succeeded and self._active and self._one_shot:
            self._active = False
            self._expires_at = 0.0
            self._blocked_ips.clear()
            self._blocked_devices.clear()
            return True
        return False
