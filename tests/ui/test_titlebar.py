"""Kiểm thử thanh điều khiển cửa sổ tích hợp Kiểu B (`teleport.ui.titlebar`)."""

from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from teleport.ui import theme, titlebar
from teleport.ui.chat import ChatView
from teleport.ui.main_window import MainWindow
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
