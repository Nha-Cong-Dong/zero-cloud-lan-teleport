"""Kiểm thử thanh điều khiển cửa sổ tích hợp Kiểu B (`teleport.ui.titlebar`)."""

from __future__ import annotations

import ctypes
import sys

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from teleport.ui import theme, titlebar
from teleport.ui.chat import ChatView
from teleport.ui.main_window import MIN_SIZE, MainWindow
from teleport.ui.radar import DeviceListModel


def test_titlebar_disabled_on_offscreen(qapp: QApplication, qtbot) -> None:
    """Trên `offscreen`, thanh tiêu đề ở trạng thái ngủ: ẩn nút và giữ lề chừa `0`."""
    window = MainWindow()
    qtbot.addWidget(window)
    assert not window.window_chrome.enabled
    assert not window.window_chrome.active
    assert window.window_chrome.right_inset() == 0
    assert window.window_chrome.top_inset() == 0
    assert not window.window_chrome.controls.isVisible()


@pytest.mark.skipif(sys.platform != "win32", reason="chỉ kiểm tra giả lập nền tảng Windows trên win32")
def test_titlebar_enabled_positions_controls_and_reserves_insets(
    qapp: QApplication, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Khi giả lập Qt platform `'windows'`, cụm nút nổi góc trên phải và chừa lề cho PageHeader."""
    monkeypatch.setattr(titlebar, "_qt_platform", lambda: "windows")
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1120, 720)
    window.show_running("MayA", None)
    window.show()
    qapp.processEvents()

    chrome = window.window_chrome
    assert chrome.enabled
    assert chrome.active
    assert chrome.controls.isVisible()
    assert chrome.controls.x() == window.width() - titlebar.CONTROLS_WIDTH
    assert window.discover.header._chrome_right_inset == titlebar.HEADER_RIGHT_INSET

    # Bật F11: ẩn cụm nút và trả lề chừa về 0; tắt F11: hiện lại.
    chrome.set_fullscreen(True)
    assert not chrome.active
    assert not chrome.controls.isVisible()
    assert chrome.right_inset() == 0
    chrome.set_fullscreen(False)
    assert chrome.active
    assert chrome.controls.isVisible()
    assert chrome.right_inset() == titlebar.HEADER_RIGHT_INSET


@pytest.mark.skipif(sys.platform != "win32", reason="chỉ kiểm tra vùng kéo trên win32")
def test_titlebar_draggable_region_excludes_interactive_controls(
    qapp: QApplication, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Vùng trống đầu cửa sổ kéo được, nhưng nút tương tác và cụm nút cửa sổ thì không."""
    monkeypatch.setattr(titlebar, "_qt_platform", lambda: "windows")
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1120, 720)
    window.show_running("MayA", None)
    window.show()
    qapp.processEvents()

    chrome = window.window_chrome
    assert chrome.is_draggable_at(QPoint(500, 14))
    assert not chrome.is_draggable_at(QPoint(500, 200))

    close_center = chrome.controls.close_button.mapTo(window, chrome.controls.close_button.rect().center())
    assert not chrome.is_draggable_at(close_center)

    discover_center = window.discover_button.mapTo(window, window.discover_button.rect().center())
    assert not chrome.is_draggable_at(discover_center)


def test_chat_view_shifts_insets_with_info_panel(qapp: QApplication, qtbot) -> None:
    """Khi `info_panel` ẩn thì `ChatHeader` chừa lề phải; khi hiện thì `DeviceInfoPanel` chừa lề trên."""
    view = ChatView(DeviceListModel())
    qtbot.addWidget(view)
    view.resize(900, 600)
    view.info_panel.setVisible(False)
    view.set_chrome_insets(right=titlebar.HEADER_RIGHT_INSET, top=titlebar.CONTROLS_HEIGHT)
    assert view.header._chrome_right_inset == titlebar.HEADER_RIGHT_INSET
    assert view.info_panel._chrome_top_inset == 0

    view.info_panel.setVisible(True)
    view._apply_chrome_insets()
    assert view.header._chrome_right_inset == 0
    assert view.info_panel._chrome_top_inset == titlebar.CONTROLS_HEIGHT


@pytest.mark.parametrize("scheme", [Qt.ColorScheme.Light, Qt.ColorScheme.Dark])
def test_window_controls_paint_both_themes(qapp: QApplication, qtbot, scheme: Qt.ColorScheme) -> None:
    """Vẽ cụm nút bo tròn ở cả 4 trạng thái (minimize/maximize/restore/close) cho sáng và tối."""
    theme.apply(qapp, scheme)
    host = MainWindow()
    qtbot.addWidget(host)
    controls = host.window_chrome.controls
    controls.show()
    controls.maximize_button.set_kind("maximize")
    assert not controls.grab().isNull()
    controls.maximize_button.set_kind("restore")
    controls.maximize_button.set_native_hovered(True)
    assert not controls.grab().isNull()
    controls.maximize_button.set_native_pressed(True)
    assert not controls.grab().isNull()


@pytest.mark.skipif(sys.platform != "win32", reason="chỉ kiểm tra WM_GETMINMAXINFO trên win32")
@pytest.mark.parametrize("dpr", [1.0, 1.5, 2.0])
def test_titlebar_getminmaxinfo_preserves_min_size_and_work_area(
    qapp: QApplication, qtbot, monkeypatch: pytest.MonkeyPatch, dpr: float
) -> None:
    """`WM_GETMINMAXINFO` điền `ptMinTrackSize` theo `MIN_SIZE * dpr` và vẫn giữ `rcWork` tránh taskbar."""
    monkeypatch.setattr(titlebar, "_qt_platform", lambda: "windows")
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1120, 720)
    window.show()
    qapp.processEvents()

    rc_monitor = titlebar._wintypes.RECT(0, 0, 1920, 1080)
    rc_work = titlebar._wintypes.RECT(0, 0, 1920, 1040)
    monkeypatch.setattr(titlebar, "_monitor_rects", lambda _hwnd: (rc_monitor, rc_work))
    monkeypatch.setattr(window, "devicePixelRatioF", lambda: dpr)

    mmi = titlebar._MINMAXINFO()
    msg = titlebar._MSG()
    msg.hwnd = 0x1234
    msg.message = titlebar._WM_GETMINMAXINFO
    msg.lParam = ctypes.addressof(mmi)

    handled = window.window_chrome.handle_native_event(
        titlebar._NATIVE_EVENT_TYPE,
        ctypes.addressof(msg),
    )
    assert handled == (True, 0)
    assert (mmi.ptMaxPosition.x, mmi.ptMaxPosition.y) == (0, 0)
    assert (mmi.ptMaxSize.x, mmi.ptMaxSize.y) == (1920, 1040)
    assert mmi.ptMinTrackSize.x == round(MIN_SIZE.width() * dpr)
    assert mmi.ptMinTrackSize.y == round(MIN_SIZE.height() * dpr)


@pytest.mark.skipif(sys.platform != "win32", reason="chỉ kiểm tra WM_NCHITTEST khi phóng to trên win32")
@pytest.mark.parametrize("dpr", [1.0, 1.75])
def test_titlebar_maximized_top_right_corner_hits_close_not_caption(
    qapp: QApplication, qtbot, monkeypatch: pytest.MonkeyPatch, dpr: float
) -> None:
    """Khi phóng to, bỏ lề trên/phải để góc `(width-1, 0)` trúng nút Đóng (`_HTCLIENT`), không `HTCAPTION`."""
    monkeypatch.setattr(titlebar, "_qt_platform", lambda: "windows")
    orig_user32 = titlebar._user32
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1097, 680)
    window.show_running("MayA", None)
    window.showMaximized()
    qapp.processEvents()

    chrome = window.window_chrome
    assert chrome.controls.y() == 0
    assert chrome.controls.width() == titlebar.BUTTON_WIDTH * 3
    assert chrome.controls.x() == window.width() - titlebar.BUTTON_WIDTH * 3

    corner = QPoint(window.width() - 1, 0)
    assert chrome._button_rect_in_window(chrome.controls.close_button).contains(corner)
    assert not chrome.is_draggable_at(corner)

    class _FakeUser32:
        def IsZoomed(self, _hwnd: int) -> int:
            return 1

        def ScreenToClient(self, _hwnd: int, _pt_ptr: object) -> int:
            return 1

    monkeypatch.setattr(titlebar, "_user32", lambda: _FakeUser32())
    monkeypatch.setattr(window, "devicePixelRatioF", lambda: dpr)

    phys_x = round(window.width() * dpr) - 1
    msg = titlebar._MSG()
    msg.hwnd = 0x1234
    msg.message = titlebar._WM_NCHITTEST
    msg.lParam = (0 << 16) | (phys_x & 0xFFFF)

    handled = chrome.handle_native_event(titlebar._NATIVE_EVENT_TYPE, ctypes.addressof(msg))
    assert handled == (True, titlebar._HTCLIENT)

    # Khôi phục trạng thái thường -> trả lại lề trên y=2 và CONTROLS_MARGIN_END.
    monkeypatch.setattr(titlebar, "_user32", orig_user32)
    window.showNormal()
    qapp.processEvents()
    chrome.sync_layout()
    assert chrome.controls.y() == 2
    assert chrome.controls.width() == titlebar.CONTROLS_WIDTH
