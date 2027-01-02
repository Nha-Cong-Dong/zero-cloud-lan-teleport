"""Hộp thoại kết nối trực tiếp không cần Wi-Fi chung và trạng thái cáp USB.

Cung cấp hai luồng thao tác trên một cửa sổ không chặn (`show()`, cấm `exec()`):
- **Phát Wi-Fi tạm (Host):** bật điểm phát Wi-Fi trực tiếp qua `Node.start_direct_host`,
  hiển thị mã QR SVG đơn sắc (render qua `ui.icons.render_svg`) và chuỗi bàn giao để máy kia nối vào.
- **Nối vào máy phát (Client):** dán chuỗi `teleport-direct://v1?...` để tự động nối vào Wi-Fi tạm
  và mở kênh mTLS qua `Node.connect_direct_uri`.
- **Cáp USB:** hiển thị trạng thái kết nối USB Tethering (`Node.local_usb_ips`) nếu đã cắm cáp.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import shiboken6
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QCloseEvent, QGuiApplication, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from teleport.core.direct_link import DirectEndpoint, encode_direct_uri
from teleport.ui import icons

if TYPE_CHECKING:
    from teleport.app.node import Node
    from teleport.ui.bridge import NodeHost

log = logging.getLogger("teleport.ui.direct_link")

_QR_PIXMAP_SIZE = 220


class DirectLinkDialog(QDialog):
    """Hộp thoại kết nối trực tiếp không cần router và hiển thị trạng thái cáp USB."""

    def __init__(self, host: NodeHost, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._host = host
        self._active_uri: str = ""
        self._host_starting = False
        self._host_running = False
        self._client_connecting = False
        self._client_connected = False
        self._closed = False
        self._host_seq = 0
        self._scan_seq = 0
        self._connect_seq = 0

        self.setObjectName("directLinkDialog")
        self.setWindowTitle(
            QCoreApplication.translate("DirectLinkDialog", "Kết nối trực tiếp (không cần Wi-Fi chung)")
        )
        self.setMinimumWidth(440)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        self._usb_banner = QLabel(self)
        self._usb_banner.setObjectName("directUsbBanner")
        self._usb_banner.setWordWrap(True)
        self._usb_banner.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self._usb_banner)

        self._tabs = QTabWidget(self)
        self._tabs.addTab(
            self._build_host_tab(),
            QCoreApplication.translate("DirectLinkDialog", "Phát Wi-Fi trực tiếp"),
        )
        self._tabs.addTab(
            self._build_client_tab(),
            QCoreApplication.translate("DirectLinkDialog", "Nối vào máy phát"),
        )
        root.addWidget(self._tabs)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("directStatusLabel")
        self._status_label.setWordWrap(True)
        self._status_label.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self._status_label)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self._close_btn = QPushButton(QCoreApplication.translate("DirectLinkDialog", "Đóng"), self)
        self._close_btn.clicked.connect(self.close)
        footer.addWidget(self._close_btn)
        root.addLayout(footer)

        self.refresh_usb_status()

    def _build_host_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        hint = QLabel(
            QCoreApplication.translate(
                "DirectLinkDialog",
                "Tạo một mạng Wi-Fi tạm để máy khác quét mã QR và truyền tệp trực tiếp "
                "khi không có router hoặc Wi-Fi công cộng bị chặn.",
            ),
            tab,
        )
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(hint)

        self._qr_label = QLabel(tab)
        self._qr_label.setObjectName("directQrLabel")
        self._qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._qr_label.setMinimumSize(_QR_PIXMAP_SIZE, _QR_PIXMAP_SIZE)
        self._qr_label.setFrameShape(QFrame.Shape.StyledPanel)
        self._qr_label.setText(
            QCoreApplication.translate("DirectLinkDialog", "Bấm “Bắt đầu phát” để tạo mã QR")
        )
        self._qr_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self._qr_label)

        self._uri_field = QLineEdit(tab)
        self._uri_field.setObjectName("directHostUriField")
        self._uri_field.setReadOnly(True)
        self._uri_field.setPlaceholderText(
            QCoreApplication.translate("DirectLinkDialog", "Mã bàn giao sẽ hiện ở đây")
        )
        self._uri_field.setAccessibleName(
            QCoreApplication.translate("DirectLinkDialog", "Chuỗi bàn giao kết nối trực tiếp")
        )
        layout.addWidget(self._uri_field)

        btn_row = QHBoxLayout()
        self._start_host_btn = QPushButton(
            QCoreApplication.translate("DirectLinkDialog", "Bắt đầu phát"), tab
        )
        self._start_host_btn.setObjectName("directStartHostButton")
        self._start_host_btn.clicked.connect(self._on_start_host)
        btn_row.addWidget(self._start_host_btn)

        self._stop_host_btn = QPushButton(QCoreApplication.translate("DirectLinkDialog", "Dừng phát"), tab)
        self._stop_host_btn.setObjectName("directStopHostButton")
        self._stop_host_btn.setEnabled(False)
        self._stop_host_btn.clicked.connect(self._on_stop_mode)
        btn_row.addWidget(self._stop_host_btn)

        self._copy_uri_btn = QPushButton(QCoreApplication.translate("DirectLinkDialog", "Chép mã"), tab)
        self._copy_uri_btn.setObjectName("directCopyUriButton")
        self._copy_uri_btn.setEnabled(False)
        self._copy_uri_btn.clicked.connect(self._on_copy_uri)
        btn_row.addWidget(self._copy_uri_btn)
        layout.addLayout(btn_row)

        return tab

    def _build_client_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        hint = QLabel(
            QCoreApplication.translate(
                "DirectLinkDialog",
                "Dán chuỗi kết nối (teleport-direct://v1?...) lấy từ máy đang phát để nối trực tiếp.",
            ),
            tab,
        )
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(hint)

        self._client_uri_input = QLineEdit(tab)
        self._client_uri_input.setObjectName("directClientUriInput")
        self._client_uri_input.setPlaceholderText("teleport-direct://v1?...")
        self._client_uri_input.setAccessibleName(
            QCoreApplication.translate("DirectLinkDialog", "Nhập chuỗi bàn giao kết nối trực tiếp")
        )
        self._client_uri_input.returnPressed.connect(self._on_connect_client)
        layout.addWidget(self._client_uri_input)

        btn_row = QHBoxLayout()
        self._connect_btn = QPushButton(QCoreApplication.translate("DirectLinkDialog", "Kết nối ngay"), tab)
        self._connect_btn.setObjectName("directConnectButton")
        self._connect_btn.clicked.connect(self._on_connect_client)
        btn_row.addWidget(self._connect_btn)

        self._disconnect_btn = QPushButton(
            QCoreApplication.translate("DirectLinkDialog", "Ngắt Wi-Fi tạm"), tab
        )
        self._disconnect_btn.setObjectName("directDisconnectButton")
        self._disconnect_btn.clicked.connect(self._on_stop_mode)
        btn_row.addWidget(self._disconnect_btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        layout.addStretch(1)
        return tab

    def refresh_usb_status(self) -> None:
        """Đọc danh sách IPv4 qua cáp USB từ `Node` (không chặn luồng Qt)."""
        self._scan_seq += 1
        seq = self._scan_seq

        def _read(node: Node) -> tuple[str, ...]:
            return node.local_usb_ips

        def _done(outcome: tuple[str, ...] | BaseException) -> None:
            if not shiboken6.isValid(self) or self._closed or seq != self._scan_seq:
                return
            if isinstance(outcome, BaseException) or not outcome:
                self._usb_banner.setText(
                    QCoreApplication.translate(
                        "DirectLinkDialog",
                        "Cáp USB: chưa phát hiện. Cắm cáp USB và bật Chia sẻ kết nối USB "
                        "trên điện thoại để truyền tốc độ cao.",
                    )
                )
                return
            joined = ", ".join(outcome)
            self._usb_banner.setText(
                QCoreApplication.translate(
                    "DirectLinkDialog",
                    "Cáp USB đang sẵn sàng (%1) — tự động ưu tiên đường truyền cáp.",
                ).replace("%1", joined)
            )

        try:
            self._host.call(_read, on_done=_done)
        except Exception:
            self._usb_banner.setText(
                QCoreApplication.translate(
                    "DirectLinkDialog",
                    "Cáp USB: cắm cáp và bật Chia sẻ kết nối USB trên điện thoại để truyền tốc độ cao.",
                )
            )

    @staticmethod
    def _submit_stop_direct_mode(host: NodeHost, reason: str) -> None:
        async def _stop(node: Node) -> None:
            await node.stop_direct_mode(reason)

        try:
            host.submit(_stop)
        except Exception:
            log.debug("không gửi được lệnh dừng direct mode (%s)", reason, exc_info=True)

    def _on_start_host(self) -> None:
        self._host_seq += 1
        seq = self._host_seq
        host = self._host
        self._host_starting = True
        self._start_host_btn.setEnabled(False)
        self._stop_host_btn.setEnabled(True)
        self._status_label.setText(
            QCoreApplication.translate("DirectLinkDialog", "Đang khởi tạo điểm phát Wi-Fi tạm…")
        )

        async def _run(node: Node) -> tuple[DirectEndpoint, str]:
            endpoint = await node.start_direct_host()
            svg = node.direct_mode_qr_svg()
            return endpoint, svg

        def _done(outcome: tuple[DirectEndpoint, str] | BaseException) -> None:
            stale = not shiboken6.isValid(self) or self._closed or seq != self._host_seq
            if stale:
                if not isinstance(outcome, BaseException):
                    self._submit_stop_direct_mode(host, "canceled_while_starting")
                return
            self._host_starting = False
            if isinstance(outcome, BaseException):
                self._host_running = False
                self._start_host_btn.setEnabled(True)
                self._stop_host_btn.setEnabled(False)
                self._status_label.setText(
                    str(outcome)
                    or QCoreApplication.translate("DirectLinkDialog", "Không thể bật điểm phát Wi-Fi tạm.")
                )
                return
            endpoint, svg = outcome
            uri = encode_direct_uri(endpoint)
            self._active_uri = uri
            self._host_running = True
            self._uri_field.setText(uri)
            self._copy_uri_btn.setEnabled(True)
            self._stop_host_btn.setEnabled(True)
            dpr = max(1.0, float(self.devicePixelRatioF()))
            pixmap = icons.render_svg(svg.encode("utf-8"), _QR_PIXMAP_SIZE, dpr)
            self._qr_label.setPixmap(pixmap)
            msg = QCoreApplication.translate(
                "DirectLinkDialog",
                "Đang phát mạng %1 — dùng máy kia quét mã QR trong vòng 2 phút.",
            )
            self._status_label.setText(msg.replace("%1", endpoint.ssid))

        try:
            host.submit(_run, on_done=_done)
        except Exception as exc:
            self._host_starting = False
            self._host_running = False
            self._start_host_btn.setEnabled(True)
            self._stop_host_btn.setEnabled(False)
            self._status_label.setText(str(exc))

    def _on_connect_client(self) -> None:
        uri = self._client_uri_input.text().strip()
        if not uri:
            self._status_label.setText(
                QCoreApplication.translate("DirectLinkDialog", "Hãy dán chuỗi kết nối trước khi tiếp tục.")
            )
            return
        self._connect_seq += 1
        seq = self._connect_seq
        host = self._host
        self._client_connecting = True
        self._connect_btn.setEnabled(False)
        self._status_label.setText(
            QCoreApplication.translate("DirectLinkDialog", "Đang nối vào Wi-Fi tạm của máy phát…")
        )

        async def _run(node: Node) -> DirectEndpoint:
            return await node.connect_direct_uri(uri)

        def _done(outcome: DirectEndpoint | BaseException) -> None:
            stale = not shiboken6.isValid(self) or self._closed or seq != self._connect_seq
            if stale:
                if not isinstance(outcome, BaseException):
                    self._submit_stop_direct_mode(host, "canceled_while_connecting")
                return
            self._client_connecting = False
            self._connect_btn.setEnabled(True)
            if isinstance(outcome, BaseException):
                self._client_connected = False
                self._status_label.setText(
                    str(outcome)
                    or QCoreApplication.translate("DirectLinkDialog", "Không thể nối vào Wi-Fi tạm.")
                )
                return
            self._client_connected = True
            endpoint = outcome
            msg = QCoreApplication.translate(
                "DirectLinkDialog",
                "Đã nối vào %1 (%2:%3). Đang thiết lập kênh truyền bảo mật…",
            )
            self._status_label.setText(
                msg.replace("%1", endpoint.ssid)
                .replace("%2", endpoint.ipv4)
                .replace("%3", str(endpoint.port))
            )

        try:
            host.submit(_run, on_done=_done)
        except Exception as exc:
            self._client_connecting = False
            self._connect_btn.setEnabled(True)
            self._status_label.setText(str(exc))

    def _on_stop_mode(self) -> None:
        self._host_seq += 1
        self._connect_seq += 1
        self._host_starting = False
        self._host_running = False
        self._client_connecting = False
        self._client_connected = False
        self._active_uri = ""
        self._uri_field.clear()
        self._copy_uri_btn.setEnabled(False)
        self._stop_host_btn.setEnabled(False)
        self._start_host_btn.setEnabled(True)
        self._connect_btn.setEnabled(True)
        self._qr_label.clear()
        self._qr_label.setText(
            QCoreApplication.translate("DirectLinkDialog", "Bấm “Bắt đầu phát” để tạo mã QR")
        )
        self._status_label.setText(
            QCoreApplication.translate("DirectLinkDialog", "Đã dừng chế độ kết nối trực tiếp.")
        )
        self._submit_stop_direct_mode(self._host, "user_stopped")

    def _on_copy_uri(self) -> None:
        if not self._active_uri:
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._active_uri)
            self._status_label.setText(
                QCoreApplication.translate("DirectLinkDialog", "Đã chép mã kết nối vào bảng tạm.")
            )

    def showEvent(self, event: QShowEvent) -> None:
        self._closed = False
        super().showEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._closed = True
        need_stop = (
            self._host_running or self._host_starting or self._client_connecting or self._client_connected
        )
        self._scan_seq += 1
        if need_stop:
            self._on_stop_mode()
        else:
            self._host_seq += 1
            self._connect_seq += 1
            self._start_host_btn.setEnabled(True)
            self._stop_host_btn.setEnabled(False)
            self._connect_btn.setEnabled(True)
        super().closeEvent(event)
