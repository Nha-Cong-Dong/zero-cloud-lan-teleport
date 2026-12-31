"""Quản lý phiên Chế độ khách qua Web QR ở tầng ứng dụng (v1.2.0).

Điều phối máy chủ HTTP nội bộ, địa chỉ IP mạng nội bộ, sinh mã QR (ASCII / SVG)
và các thông báo tiến độ gửi/nhận tệp với điện thoại.
"""

from __future__ import annotations

import ipaddress
import logging
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport.core.links import format_host_port
from teleport.core.qr import (
    encode_qr,
    encode_wifi_qr,
    format_wifi_qr,
    render_ascii,
    render_svg,
)
from teleport.net.discovery import local_ipv4_addresses, local_ipv4_interfaces
from teleport.net.web_design_tokens import WEB_DEFAULT_ACCENT
from teleport.net.web_guest import DEFAULT_INACTIVITY_TIMEOUT, GuestScope, WebGuestHttpServer

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

log = logging.getLogger("teleport.app.web_guest")

DEFAULT_WEB_GUEST_PORT = 7777


def make_wifi_qr(
    ssid: str,
    password: str = "",
    *,
    security: str = "WPA",
    hidden: bool = False,
) -> tuple[str, list[list[bool]], str, str]:
    """Sinh payload và mã QR kết nối Wi-Fi (ASCII + SVG) cho điện thoại."""
    payload = format_wifi_qr(ssid, password, security=security, hidden=hidden)
    matrix = encode_wifi_qr(ssid, password, security=security, hidden=hidden)
    return (
        payload,
        matrix,
        render_ascii(matrix, border=2),
        render_svg(matrix, border=4, scale=8),
    )


@dataclass(frozen=True)
class GuestSessionInfo:
    """Thông tin chi tiết về phiên kết nối chế độ khách đang hoạt động."""

    token: str
    port: int
    local_ip: str
    url: str
    qr_matrix: list[list[bool]] = field(repr=False)
    qr_ascii: str = field(repr=False)
    qr_svg: str = field(repr=False)
    scope: GuestScope = GuestScope.BOTH
    one_shot: bool = False
    short_url: str = ""
    pin: str = ""
    receive_dir: Path | None = None


class WebGuestManager:
    """Quản trị viên điều phối phiên chế độ khách cho ZCL Teleport."""

    def __init__(
        self,
        receive_dir: Path,
        device_name: str = "ZCL Teleport",
        inactivity_timeout: float = DEFAULT_INACTIVITY_TIMEOUT,
        on_upload_start: Callable[[str, int], None] | None = None,
        on_upload_progress: Callable[[str, int, int], None] | None = None,
        on_upload_complete: Callable[[str, int, Path], None] | None = None,
        on_session_timeout: Callable[[], None] | None = None,
        on_text_received: Callable[[str], None] | None = None,
        on_clients_changed: Callable[[int], None] | None = None,
        on_peers_changed: Callable[[list[dict[str, Any]]], None] | None = None,
        on_peer_text_received: Callable[[str, str, str], None] | None = None,
        on_peer_upload_complete: Callable[[str, str, str, int, Path], None] | None = None,
        on_peer_upload_aborted: Callable[[str, str, str], None] | None = None,
        theme: str = "system",
        accent: str = WEB_DEFAULT_ACCENT,
        auto_accept: bool = True,
        on_upload_request: Callable[[str, str, str, str, int], None] | None = None,
        on_download_start: Callable[[str, str, str, int], None] | None = None,
        on_download_progress: Callable[[str, str, int, int], None] | None = None,
        on_download_complete: Callable[[str, str, str, int], None] | None = None,
        on_session_extended: Callable[[float | None], None] | None = None,
        font_bytes: bytes | None = None,
    ) -> None:
        self.receive_dir = receive_dir
        self.device_name = device_name
        self.inactivity_timeout = inactivity_timeout
        self.theme = theme
        self.accent = accent
        self.auto_accept = bool(auto_accept)
        self._font_bytes = font_bytes

        self.on_upload_start = on_upload_start
        self.on_upload_progress = on_upload_progress
        self.on_upload_complete = on_upload_complete
        self.on_session_timeout = on_session_timeout
        self.on_text_received = on_text_received
        self.on_clients_changed = on_clients_changed
        self.on_peers_changed = on_peers_changed
        self.on_peer_text_received = on_peer_text_received
        self.on_peer_upload_complete = on_peer_upload_complete
        self.on_peer_upload_aborted = on_peer_upload_aborted
        self.on_upload_request = on_upload_request
        self.on_download_start = on_download_start
        self.on_download_progress = on_download_progress
        self.on_download_complete = on_download_complete
        self.on_session_extended = on_session_extended

        self._server: WebGuestHttpServer | None = None
        self._session_info: GuestSessionInfo | None = None
        self._peer_upload_dirs: dict[str, Path] = {}

    @property
    def session_info(self) -> GuestSessionInfo | None:
        return self._session_info

    @property
    def is_running(self) -> bool:
        return self._server is not None

    async def start_session(
        self,
        shared_files: Sequence[Path] | None = None,
        preferred_ip: str | None = None,
        port: int | None = None,
        *,
        scope: GuestScope = GuestScope.BOTH,
        one_shot: bool = False,
        shared_targets: Sequence[tuple[Path, str | None]] | None = None,
    ) -> GuestSessionInfo:
        """Khởi động một phiên chế độ khách mới, sinh mã QR và URL kết nối."""
        if self._server is not None:
            await self.stop_session()

        scope = GuestScope(scope)
        token = secrets.token_hex(16)
        pin = f"{secrets.randbelow(1_000_000):06d}"

        self._server = WebGuestHttpServer(
            token=token,
            upload_dir=self.receive_dir,
            device_name=self.device_name,
            inactivity_timeout=self.inactivity_timeout,
            on_upload_start=self.on_upload_start,
            on_upload_progress=self.on_upload_progress,
            on_upload_complete=self.on_upload_complete,
            on_session_timeout=self._handle_timeout,
            scope=scope,
            one_shot=one_shot,
            on_text_received=self.on_text_received,
            on_clients_changed=self.on_clients_changed,
            on_peers_changed=self.on_peers_changed,
            on_peer_text_received=self.on_peer_text_received,
            on_peer_upload_complete=self.on_peer_upload_complete,
            on_peer_upload_aborted=self.on_peer_upload_aborted,
            pin=pin,
            theme=self.theme,
            accent=self.accent,
            auto_accept=self.auto_accept,
            on_upload_request=self.on_upload_request,
            on_download_start=self.on_download_start,
            on_download_progress=self.on_download_progress,
            on_download_complete=self.on_download_complete,
            on_session_extended=self.on_session_extended,
            font_bytes=self._font_bytes,
        )

        if shared_targets:
            for p, target_pid in shared_targets:
                if p.is_file() or p.is_dir():
                    await self._server.add_shared_file_async(p, peer_id=target_pid)
        elif shared_files:
            for p in shared_files:
                if p.is_file() or p.is_dir():
                    await self._server.add_shared_file_async(p)
        for pid, pdir in self._peer_upload_dirs.items():
            self._server.set_peer_upload_dir(pid, pdir)

        if port is None:
            try:
                bound_port = await self._server.start(host="0.0.0.0", port=DEFAULT_WEB_GUEST_PORT)
            except OSError:
                log.info(
                    "Cổng ưu tiên %d đang bận, chuyển sang chọn cổng ngẫu nhiên",
                    DEFAULT_WEB_GUEST_PORT,
                )
                bound_port = await self._server.start(host="0.0.0.0", port=0)
        else:
            bound_port = await self._server.start(host="0.0.0.0", port=port)

        # Chọn địa chỉ IP mạng nội bộ tốt nhất
        local_ip = self._select_local_ip(preferred_ip)
        short_url = f"http://{format_host_port(local_ip, bound_port)}"
        url = f"{short_url}/?token={token}"

        qr_matrix = encode_qr(url, level="L")
        qr_ascii = render_ascii(qr_matrix, border=2)
        qr_svg = render_svg(qr_matrix, border=4, scale=8)

        self._session_info = GuestSessionInfo(
            token=token,
            port=bound_port,
            local_ip=local_ip,
            url=url,
            qr_matrix=qr_matrix,
            qr_ascii=qr_ascii,
            qr_svg=qr_svg,
            scope=scope,
            one_shot=one_shot,
            short_url=short_url,
            pin=pin,
            receive_dir=self.receive_dir,
        )

        log.info("Khởi tạo thành công phiên khách: %s", short_url)
        return self._session_info

    async def stop_session(self) -> None:
        """Dừng phiên chế độ khách hiện tại."""
        if self._server:
            srv = self._server
            self._server = None
            self._session_info = None
            await srv.stop()
            log.info("Đã đóng phiên khách")

    def add_file_to_share(
        self,
        path: Path,
        *,
        peer_id: str | None = None,
        batch_id: str | None = None,
    ) -> str:
        """Thêm tệp vào danh sách chia sẻ khi phiên đang chạy."""
        if not self._server:
            raise RuntimeError("Phiên chế độ khách chưa được khởi động")
        return self._server.add_shared_file(path, peer_id=peer_id, batch_id=batch_id)

    async def add_file_to_share_async(
        self,
        path: Path,
        *,
        peer_id: str | None = None,
        batch_id: str | None = None,
    ) -> str:
        """Thêm tệp/thư mục bất đồng bộ (tính dung lượng thư mục ngoài event loop)."""
        if not self._server:
            raise RuntimeError("Phiên chế độ khách chưa được khởi động")
        return await self._server.add_shared_file_async(path, peer_id=peer_id, batch_id=batch_id)

    def cancel_upload(self, upload_id: str) -> bool:
        """Chủ động hủy một lượt tải lên từ trình duyệt."""
        if self._server is None:
            return False
        return self._server.cancel_upload(upload_id)

    def remove_shared_file(self, file_id: str) -> None:
        """Bỏ tệp khỏi danh sách chia sẻ."""
        if not self._server:
            return
        self._server.remove_shared_file(file_id)

    def shared_files_snapshot(self) -> list[tuple[str, str, Path, int, bool]]:
        """Trả danh sách `(file_id, name, path, size, is_dir)` hiện đang chia sẻ."""
        if not self._server:
            return []
        return [
            (fid, name, path, size, fid in self._server._shared_dirs)
            for fid, (name, path, size) in self._server.shared_files.items()
        ]

    def online_peers_snapshot(self) -> list[dict[str, Any]]:
        """Trả danh sách máy khách trình duyệt đang trực tuyến."""
        if not self._server:
            return []
        return self._server._hub.list_online_peers()

    def send_text(self, text: str, *, peer_id: str | None = None) -> dict[str, Any]:
        """Gửi một tin nhắn văn bản tới trình duyệt khách (riêng một thiết bị hoặc chung)."""
        if not self._server:
            raise RuntimeError("Phiên chế độ khách chưa được khởi động")
        return self._server.push_text(text, peer_id=peer_id)

    def set_auto_accept(self, enabled: bool) -> None:
        """Cập nhật chế độ tự động nhận file cho phiên khách hiện tại."""
        self.auto_accept = bool(enabled)
        if self._server is not None:
            self._server.set_auto_accept(self.auto_accept)

    def available_interfaces(self) -> tuple[tuple[str, str], ...]:
        """Danh sách `(tên card mạng, IPv4)` có thể chọn làm địa chỉ hiển thị QR."""
        try:
            return local_ipv4_interfaces()
        except Exception:
            return ()

    def update_display_ip(self, ip: str) -> GuestSessionInfo:
        """Đổi địa chỉ IP hiển thị trên URL và mã QR mà không cần khởi động lại máy chủ HTTP."""
        if self._server is None or self._session_info is None:
            raise RuntimeError("Phiên chế độ khách chưa được khởi động")
        canonical = str(ipaddress.ip_address(ip.strip()))
        cur = self._session_info
        short_url = f"http://{format_host_port(canonical, cur.port)}"
        url = f"{short_url}/?token={cur.token}"
        qr_matrix = encode_qr(url, level="L")
        qr_ascii = render_ascii(qr_matrix, border=2)
        qr_svg = render_svg(qr_matrix, border=4, scale=8)
        self._session_info = GuestSessionInfo(
            token=cur.token,
            port=cur.port,
            local_ip=canonical,
            url=url,
            qr_matrix=qr_matrix,
            qr_ascii=qr_ascii,
            qr_svg=qr_svg,
            scope=cur.scope,
            one_shot=cur.one_shot,
            short_url=short_url,
            pin=cur.pin,
            receive_dir=cur.receive_dir,
        )
        return self._session_info

    def set_inactivity_timeout(self, seconds: float) -> None:
        """Đổi thời hạn tự tắt phiên (`<= 0` = không tự tắt)."""
        self.inactivity_timeout = float(seconds)
        if self._server is not None:
            self._server.set_inactivity_timeout(self.inactivity_timeout)

    def extend_session(self, extra_seconds: float = 600.0) -> dict[str, Any]:
        """Gia hạn phiên thêm `extra_seconds` giây."""
        if self._server is None:
            return {"ok": False}
        return self._server.extend_session(extra_seconds)

    def remaining_seconds(self) -> float | None:
        """Số giây còn lại của phiên (None nếu chưa chạy hoặc đặt không tự tắt)."""
        if self._server is None:
            return None
        return self._server.remaining_seconds()

    def set_appearance(self, theme: str, accent: str) -> None:
        """Cập nhật giao diện sáng/tối và màu nhấn cho phiên khách đang chạy."""
        self.theme = theme
        self.accent = accent
        if self._server is not None:
            self._server.set_appearance(theme, accent)

    def set_peer_upload_dir(self, peer_id: str, path: Path | None) -> None:
        """Đặt hoặc gỡ (`None`) thư mục nhận riêng cho một thiết bị trình duyệt."""
        if path is None:
            self._peer_upload_dirs.pop(peer_id, None)
        else:
            self._peer_upload_dirs[peer_id] = path
        if self._server is not None:
            self._server.set_peer_upload_dir(peer_id, path)

    def peer_upload_dir(self, peer_id: str) -> Path | None:
        """Trả thư mục nhận riêng đã đặt cho `peer_id` (hoặc `None`)."""
        return self._peer_upload_dirs.get(peer_id)

    def resolve_upload_request(self, upload_id: str, accept: bool) -> bool:
        """Phản hồi yêu cầu gửi tệp từ trình duyệt khi tắt tự động nhận tệp."""
        if self._server is None:
            return False
        return self._server.resolve_upload_request(upload_id, accept)

    def _select_local_ip(self, preferred_ip: str | None = None) -> str:
        """Lựa chọn địa chỉ IPv4 nội bộ phù hợp để điện thoại kết nối."""
        if preferred_ip:
            return preferred_ip

        addrs = local_ipv4_addresses()
        for addr in addrs:
            try:
                ip_obj = ipaddress.ip_address(addr)
                if ip_obj.is_private and not ip_obj.is_loopback:
                    return addr
            except ValueError:
                continue

        # Nếu không tìm thấy IP riêng nào thì dùng loopback
        return addrs[0] if addrs else "127.0.0.1"

    def _handle_timeout(self) -> None:
        self._server = None
        self._session_info = None
        if self.on_session_timeout:
            try:
                self.on_session_timeout()
            except Exception as e:
                log.error("Lỗi callback timeout: %s", e)
