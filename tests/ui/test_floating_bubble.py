"""Kiểm thử bong bóng thả file nổi (`ui/floating_bubble.py`) và nối vào `GuiApp`."""

from __future__ import annotations

import contextlib
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QContextMenuEvent, QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from teleport.app.devices import DeviceView
from teleport.app.settings import Settings
from teleport.ui import i18n, motion
from teleport.ui.floating_bubble import (
    BUBBLE_SIZE,
    DRAG_THRESHOLD,
    EDGE_MARGIN,
    POPUP_SLIDE_PX,
    FloatingBubble,
    animate_popup_from_bubble,
    default_position,
    snap_to_edge,
)
from teleport.ui.placement import ScreenArea
from teleport.ui.widgets import AvatarKind, Presence

PEER_ID = "a71c04d2" + "e" * 24
OTHER_ID = "0f0f0f0f" + "1" * 24


def _screens_dual() -> list[ScreenArea]:
    return [
        ScreenArea("Primary", 0, 0, 1920, 1080, 1.0),
        ScreenArea("Secondary", 1920, 0, 1280, 720, 1.0),
    ]


def _make_bubble(qtbot, screens=None) -> FloatingBubble:
    fn = (lambda: [ScreenArea("Primary", 0, 0, 1000, 700, 1.0)]) if screens is None else screens
    bubble = FloatingBubble(screens_fn=fn)
    qtbot.addWidget(bubble)
    return bubble


@pytest.fixture
def gapp_factory(qapp, config_dir, monkeypatch):
    from teleport.ui import tray as tray_mod
    from teleport.ui.app import GuiApp

    monkeypatch.setattr(tray_mod, "is_available", lambda: False)
    created: list[GuiApp] = []

    def make(saved: Settings | None = None) -> GuiApp:
        ctrl = GuiApp(qapp, config_dir("bubble", identity=False), saved=saved)
        created.append(ctrl)
        return ctrl

    yield make

    for ctrl in created:
        with contextlib.suppress(Exception):
            ctrl.shutdown()
        with contextlib.suppress(Exception):
            ctrl.window.hide()
            ctrl.window.deleteLater()
    qapp.processEvents()


# =================================================================================================
# Hàm bố cục thuần (`default_position`, `snap_to_edge`)
# =================================================================================================


def test_default_position_falls_back_when_no_screens_and_uses_bottom_right():
    assert default_position([]) == (EDGE_MARGIN, EDGE_MARGIN)
    screens = [ScreenArea("P", 100, 50, 1200, 800, 1.0)]
    x, y = default_position(screens)
    assert x == 100 + 1200 - BUBBLE_SIZE - EDGE_MARGIN
    assert y == 50 + 800 - BUBBLE_SIZE - EDGE_MARGIN


def test_snap_to_edge_left_right_clamp_and_multi_monitor():
    screens = _screens_dual()

    # Nửa trái màn chính → hút mép trái, kẹp mép trên
    assert snap_to_edge(200, -40, screens) == (EDGE_MARGIN, EDGE_MARGIN)

    # Nửa phải màn chính → hút mép phải màn chính, kẹp mép dưới
    expected_right = 1920 - BUBBLE_SIZE - EDGE_MARGIN
    expected_bottom = 1080 - BUBBLE_SIZE - EDGE_MARGIN
    assert snap_to_edge(1500, 2000, screens) == (expected_right, expected_bottom)

    # Sang màn hình phụ bên phải → hút mép phải của màn phụ
    sec_right = 1920 + 1280 - BUBBLE_SIZE - EDGE_MARGIN
    assert snap_to_edge(2900, 200, screens) == (sec_right, 200)


# =================================================================================================
# Widget `FloatingBubble`: cờ cửa sổ, kéo, thả file, vòng %, menu, ngôn ngữ
# =================================================================================================


def test_bubble_flags_show_hide_and_snap(qtbot):
    bubble = _make_bubble(qtbot)
    flags = bubble.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert flags & Qt.WindowType.Tool
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    assert bubble.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert bubble.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert bubble.acceptDrops()
    assert (bubble.width(), bubble.height()) == (BUBBLE_SIZE, BUBBLE_SIZE)

    bubble.show_bubble(None)
    assert bubble.isVisible()
    assert (bubble.x(), bubble.y()) == (1000 - BUBBLE_SIZE - EDGE_MARGIN, 700 - BUBBLE_SIZE - EDGE_MARGIN)

    bubble.show_bubble((120, 300))
    assert (bubble.x(), bubble.y()) == (EDGE_MARGIN, 300)

    bubble.hide_bubble()
    assert not bubble.isVisible()
    bubble.dispose()


def test_bubble_drag_snaps_and_emits_position_while_click_does_not(qtbot):
    bubble = _make_bubble(qtbot)
    bubble.show_bubble((10, 200))
    moved: list[tuple[int, int]] = []
    opened: list[str] = []
    bubble.position_changed.connect(lambda x, y: moved.append((x, y)))
    bubble.open_requested.connect(lambda: opened.append("open"))

    # Dịch chuyển nhỏ hơn DRAG_THRESHOLD → coi như bấm 1 lần mở app, không đổi vị trí
    center = QPoint(BUBBLE_SIZE // 2, BUBBLE_SIZE // 2)
    QTest.mousePress(bubble, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
    QTest.mouseMove(bubble, center + QPoint(2, 1))
    QTest.mouseRelease(
        bubble, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center + QPoint(2, 1)
    )
    assert moved == []
    assert opened == ["open"]

    # Kéo sang nửa phải màn hình (> DRAG_THRESHOLD) → hút vào mép phải và phát position_changed, không mở app
    QTest.mousePress(bubble, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
    drag_delta = QPoint(800, 40)
    assert drag_delta.manhattanLength() > DRAG_THRESHOLD
    QTest.mouseMove(bubble, center + drag_delta)
    QTest.mouseRelease(bubble, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center + drag_delta)
    assert moved == [(1000 - BUBBLE_SIZE - EDGE_MARGIN, 240)]
    assert opened == ["open"]


def test_bubble_click_and_context_menu_popup_actions(qtbot, monkeypatch):
    bubble = _make_bubble(qtbot)
    bubble.show_bubble(None)
    opened: list[str] = []
    bubble.open_requested.connect(lambda: opened.append("open"))
    bubble.hide_requested.connect(lambda: opened.append("hide"))

    QTest.mouseClick(
        bubble,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(BUBBLE_SIZE // 2, BUBBLE_SIZE // 2),
    )
    assert opened == ["open"]

    popup_calls: list[QPoint] = []

    def fail_exec(*_args, **_kwargs):
        raise AssertionError("Không được gọi QMenu.exec() chặn luồng UI")

    monkeypatch.setattr(QMenu, "exec", fail_exec)
    monkeypatch.setattr(bubble._menu, "popup", lambda pos: popup_calls.append(pos))

    evt = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse,
        QPoint(10, 10),
        QPoint(100, 100),
    )
    bubble.contextMenuEvent(evt)
    assert popup_calls == [QPoint(100, 100)]

    actions = bubble.context_actions()
    assert len(actions) >= 5
    actions[0].trigger()
    assert opened == ["open", "hide"]


def test_bubble_drop_filters_local_paths_and_emits_signal(qtbot, tmp_path):
    bubble = _make_bubble(qtbot)
    dropped: list[list[Path]] = []
    bubble.files_dropped.connect(dropped.append)

    class _FakeDragEnter:
        def __init__(self, mime: QMimeData) -> None:
            self._mime = mime
            self.accepted = False
            self.ignored = False

        def mimeData(self) -> QMimeData:
            return self._mime

        def acceptProposedAction(self) -> None:
            self.accepted = True

        def ignore(self) -> None:
            self.ignored = True

    bad_mime = QMimeData()
    bad_mime.setUrls([QUrl("https://example.com/a.txt")])
    bad_enter = _FakeDragEnter(bad_mime)
    bubble.dragEnterEvent(bad_enter)
    assert bad_enter.ignored and not bad_enter.accepted
    bad_drop = _FakeDragEnter(bad_mime)
    bubble.dropEvent(bad_drop)
    assert bad_drop.ignored and dropped == []

    good_file = tmp_path / "sample.txt"
    good_mime = QMimeData()
    good_mime.setUrls([QUrl.fromLocalFile(str(good_file)), QUrl("https://example.com/skip")])
    good_enter = _FakeDragEnter(good_mime)
    bubble.dragEnterEvent(good_enter)
    assert good_enter.accepted and bubble._drag_active
    good_drop = _FakeDragEnter(good_mime)
    bubble.dropEvent(good_drop)
    assert good_drop.accepted and not bubble._drag_active
    assert dropped == [[good_file]]


def test_bubble_progress_paint_and_retranslate(qtbot):
    bubble = _make_bubble(qtbot)
    bubble.show_bubble(None)

    for value in (None, 0, 50, 100):
        bubble.set_progress(value)
        pm = bubble.grab()
        assert not pm.isNull()
        if value is not None:
            assert f"{value}%" in bubble.toolTip()

    bubble.set_progress(135)
    assert bubble.progress == 100
    bubble.set_progress(-10)
    assert bubble.progress == 0
    bubble.set_progress(None)
    assert bubble.progress is None

    i18n.set_language("en")
    bubble.retranslate()
    assert bubble.context_actions()[0].text() == "Hide bubble"
    i18n.set_language("vi")
    bubble.retranslate()
    assert bubble.context_actions()[0].text() == "Ẩn bong bóng"


def test_bubble_hover_shows_name_tag_next_to_edge_and_hides_on_leave(qtbot):
    bubble = _make_bubble(qtbot)
    bubble.set_device(PEER_ID, "Phuong Anh", Presence.ONLINE, kind=AvatarKind.DESKTOP)

    # Mép phải → nhãn tên nằm bên trái bong bóng; rê chuột lặp lại nhiều lần không làm co cỡ chữ
    bubble.show_bubble(None)
    enter_ev = QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(bubble.x() + 10, bubble.y() + 10))
    bubble.enterEvent(enter_ev)
    assert bubble.name_tag.isVisible()
    assert bubble.name_tag.text == "Phuong Anh"
    assert bubble.name_tag.x() + bubble.name_tag.width() <= bubble.x()
    first_pt = bubble.name_tag.font().pointSizeF()
    first_px = bubble.name_tag.font().pixelSize()
    for _ in range(10):
        bubble.leaveEvent(QEvent(QEvent.Type.Leave))
        bubble.enterEvent(enter_ev)
    assert bubble.name_tag.text == "Phuong Anh"
    assert bubble.name_tag.font().pointSizeF() == first_pt
    assert bubble.name_tag.font().pixelSize() == first_px
    assert first_pt > 6.0 or first_px > 8

    bubble.leaveEvent(QEvent(QEvent.Type.Leave))
    assert not bubble.name_tag.isVisible()

    # Mép trái → nhãn tên nằm bên phải bong bóng kèm tiến độ khi đang truyền
    bubble.show_bubble((10, 200))
    bubble.set_progress(45)
    bubble.enterEvent(enter_ev)
    assert bubble.name_tag.isVisible()
    assert bubble.name_tag.text == "Phuong Anh · 45%"
    assert bubble.name_tag.x() >= bubble.x() + BUBBLE_SIZE

    bubble.hide_bubble()
    assert not bubble.name_tag.isVisible()


def test_animate_popup_from_bubble_restores_geometry_and_opacity(qtbot, monkeypatch):
    w = QWidget()
    qtbot.addWidget(w)
    w.setGeometry(120, 100, 820, 560)
    w.show()
    qtbot.waitExposed(w)

    monkeypatch.setattr("teleport.ui.floating_bubble._qt_platform", lambda: "windows")
    monkeypatch.setattr(motion, "should_animate", lambda: True)
    calls: list[tuple[str, object, object]] = []
    opacities_at_reveal: list[float] = []
    monkeypatch.setattr(
        motion,
        "fade_in_window",
        lambda target, token=None: calls.append(("fade", target, token)),
    )
    monkeypatch.setattr(
        motion,
        "animate",
        lambda target, prop, end, token=None, **kw: calls.append((prop, end, kw.get("start"))),
    )

    origin = QPoint(1400, 900)
    animate_popup_from_bubble(
        w,
        origin=origin,
        reveal=lambda: opacities_at_reveal.append(w.windowOpacity()),
    )
    assert opacities_at_reveal == [0.0]
    assert [c[0] for c in calls] == ["pos", "fade"]
    assert calls[0][1] == w.pos()
    start_pos = calls[0][2]
    assert isinstance(start_pos, QPoint)
    assert 0 < start_pos.x() - w.pos().x() <= POPUP_SLIDE_PX
    assert 0 < start_pos.y() - w.pos().y() <= POPUP_SLIDE_PX
    assert calls[1][1] is w and calls[1][2] is motion.FAST

    # Khi đang phóng to: chỉ chạy fade_in_window, không dời vị trí
    calls.clear()
    monkeypatch.setattr(w, "isMaximized", lambda: True)
    animate_popup_from_bubble(w, origin=origin)
    assert [c[0] for c in calls] == ["fade"]


def test_bubble_device_avatar_tooltip_and_retranslate(qtbot):
    bubble = _make_bubble(qtbot)
    bubble.show_bubble(None)
    bubble.set_device(PEER_ID, "May-Nha", Presence.ONLINE, kind=AvatarKind.DESKTOP)
    assert bubble.device_id == PEER_ID
    assert "May-Nha" in bubble.toolTip()
    assert bubble.context_actions()[0].text() == "Ẩn bong bóng"
    assert not bubble.grab().isNull()

    i18n.set_language("en")
    bubble.retranslate()
    assert bubble.context_actions()[0].text() == "Hide bubble"
    i18n.set_language("vi")
    bubble.retranslate()
    bubble.set_device(None)
    assert bubble.device_id is None
    assert "ZCL Teleport" in bubble.toolTip()
    assert bubble.context_actions()[0].text() == "Ẩn bong bóng"
    assert not bubble.grab().isNull()


def test_bubble_dispose_idempotent_and_safe_on_language_change(qtbot):
    bubble = _make_bubble(qtbot)
    bubble.set_device(PEER_ID, "May-Nha", Presence.ONLINE, kind=AvatarKind.DESKTOP)
    bubble.show_bubble(None)
    enter_ev = QEnterEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPointF(bubble.x() + 10, bubble.y() + 10),
    )
    bubble.enterEvent(enter_ev)
    assert bubble.name_tag.isVisible()

    bubble.dispose()
    QApplication.processEvents()
    bubble.dispose()
    try:
        i18n.set_language("en")
        QApplication.processEvents()
        bubble.set_device(PEER_ID, "May-Nha", Presence.OFFLINE, kind=AvatarKind.DESKTOP)
        bubble.set_progress(15)
    finally:
        i18n.set_language("vi")
        QApplication.processEvents()


# =================================================================================================
# Nối vào `GuiApp`: khay, cài đặt, ẩn từ bong bóng, thả file
# =================================================================================================


def test_gapp_toggles_bubble_from_tray_and_context_hide_and_persists(gapp_factory, monkeypatch):
    ctrl = gapp_factory()
    saved_calls: list[dict[str, object]] = []
    fake_node = SimpleNamespace(
        set_ui_preferences=lambda **kw: saved_calls.append(kw) or True,
    )
    ctrl.host = SimpleNamespace(
        running=True,
        is_stopped=False,
        call=lambda fn, on_done=None: on_done(fn(fake_node)) if on_done else fn(fake_node),
        stop=lambda: None,
        join=lambda _t=0.0: True,
    )

    assert not ctrl.floating_bubble.isVisible()
    bubble_action = ctrl.tray.actions()[5]
    bubble_action.trigger()

    # Cửa sổ chính đang ẩn → bong bóng hiện ngay
    assert ctrl.floating_bubble.isVisible()
    assert saved_calls[-1] == {"floating_bubble": True, "floating_bubble_device": None}

    ctrl.floating_bubble.context_actions()[0].trigger()
    assert not ctrl.floating_bubble.isVisible()
    assert not bubble_action.isChecked()
    assert saved_calls[-1] == {"floating_bubble": False, "floating_bubble_device": None}


def test_gapp_bubble_hides_while_main_window_shown_and_shows_when_minimized_or_hidden(gapp_factory, qtbot):
    ctrl = gapp_factory()
    ctrl.window.resize(900, 620)
    ctrl.window.show()
    qtbot.waitExposed(ctrl.window)

    bubble_action = ctrl.tray.actions()[5]
    bubble_action.trigger()
    assert bubble_action.isChecked()
    assert not ctrl.floating_bubble.isVisible()

    # Thu nhỏ cửa sổ chính → bong bóng tự hiện
    ctrl.window.showMinimized()
    qtbot.waitUntil(ctrl.floating_bubble.isVisible, timeout=2000)

    # Mở lại cửa sổ chính → bong bóng tự ẩn
    ctrl.window.showNormal()
    qtbot.waitUntil(lambda: not ctrl.floating_bubble.isVisible(), timeout=2000)

    # Ẩn cửa sổ chính xuống khay → bong bóng tự hiện lại
    ctrl.window.hide()
    qtbot.waitUntil(ctrl.floating_bubble.isVisible, timeout=2000)


def test_gapp_device_panel_pins_bubble_routes_drop_and_unpair_hides(
    gapp_factory, tmp_path, monkeypatch, qtbot
):
    ctrl = gapp_factory()
    saved_calls: list[dict[str, object]] = []
    fake_node = SimpleNamespace(
        set_ui_preferences=lambda **kw: saved_calls.append(kw) or True,
    )
    ctrl.host = SimpleNamespace(
        running=True,
        is_stopped=False,
        call=lambda fn, on_done=None: on_done(fn(fake_node)) if on_done else fn(fake_node),
        stop=lambda: None,
        join=lambda _t=0.0: True,
    )
    sent_direct: list[tuple[str, list[Path]]] = []
    monkeypatch.setattr(
        ctrl.transfers,
        "request_send",
        lambda device_id, paths: sent_direct.append((device_id, list(paths))),
    )

    peer = DeviceView(
        device_id=PEER_ID,
        name="May-Nhan",
        os="windows",
        paired=True,
        online=True,
        connected=False,
        addresses=("192.0.2.9",),
        port=47474,
    )
    other = DeviceView(
        device_id=OTHER_ID,
        name="May-Phu",
        os="linux",
        paired=True,
        online=False,
        connected=False,
        addresses=(),
        port=None,
    )
    ctrl._on_devices(ctrl.host, (peer, other))
    ctrl.window.show_running("May-Chinh", tmp_path)
    ctrl.window.resize(1120, 660)
    ctrl.window.show()
    qtbot.waitExposed(ctrl.window)
    assert ctrl.window.open_conversation(PEER_ID)
    QApplication.processEvents()

    panel = ctrl.transfers.view.info_panel
    assert panel.isHidden(), "cột thông tin máy đóng mặc định"
    ctrl.transfers.view.header.info_button.click()
    QApplication.processEvents()
    assert not panel.isHidden()
    assert not panel.floating_bubble_switch.isChecked()
    panel.floating_bubble_switch.click()

    # Cửa sổ ứng dụng đang mở nên bong bóng chưa hiện, nhưng đã ghim thiết bị và lưu cài đặt
    assert panel.floating_bubble_switch.isChecked()
    assert ctrl.floating_bubble.device_id == PEER_ID
    assert "May-Nhan" in ctrl.floating_bubble.toolTip()
    assert saved_calls[-1] == {"floating_bubble": True, "floating_bubble_device": PEER_ID}
    assert not ctrl.floating_bubble.isVisible()

    # Ẩn cửa sổ chính → bong bóng hiện ra với đúng máy đang ghim
    ctrl.window.hide()
    qtbot.waitUntil(ctrl.floating_bubble.isVisible, timeout=2000)

    # Chuyển sang cuộc trò chuyện khác → công tắc ở cột phải của máy kia không bật
    ctrl.window.open_conversation(OTHER_ID)
    assert not panel.floating_bubble_switch.isChecked()

    # Thả file vào bong bóng → gửi thẳng tới máy đang ghim (PEER_ID), không tự bật app lên
    f = tmp_path / "report.pdf"
    ctrl.floating_bubble.files_dropped.emit([f])
    assert sent_direct == [(PEER_ID, [f])]
    assert not ctrl.window.isVisible()
    assert ctrl.floating_bubble.isVisible()

    # Nhấp đúp khi cửa sổ ẩn → mở lại cuộc trò chuyện đang ghim và tự ẩn bong bóng
    ctrl.floating_bubble.open_requested.emit()
    assert ctrl.transfers.view.device_id() == PEER_ID
    qtbot.waitUntil(lambda: not ctrl.floating_bubble.isVisible(), timeout=2000)

    # Hủy ghép đôi máy đang ghim → tắt bong bóng và xóa ghim
    ctrl._on_devices_changed((other,))
    assert not ctrl.floating_bubble.isVisible()
    assert ctrl.floating_bubble.device_id is None
    assert saved_calls[-1] == {"floating_bubble": False, "floating_bubble_device": None}


def test_gapp_bubble_drop_routes_to_send_picker_or_web_guest(gapp_factory, tmp_path, monkeypatch):
    ctrl = gapp_factory()
    f = tmp_path / "doc.pdf"
    picked: list[tuple[list[Path], bool]] = []
    web_opened: list[list[Path]] = []

    monkeypatch.setattr(
        ctrl.send_picker,
        "request",
        lambda paths, multi=False: picked.append((list(paths), bool(multi))),
    )
    monkeypatch.setattr(
        ctrl,
        "_open_web_guest",
        lambda initial_paths=(): web_opened.append(list(initial_paths)),
    )

    # Chưa ghép đôi máy nào → mở Web QR kèm file
    ctrl.window.devices.reset(())
    ctrl.floating_bubble.files_dropped.emit([f])
    assert web_opened == [[f]]
    assert picked == []

    # Có máy đã ghép đôi → mở SendPickerDialog chế độ chọn nhiều máy
    ctrl.window.devices.reset(
        [
            DeviceView(
                device_id=PEER_ID,
                name="May-Nhan",
                os="windows",
                paired=True,
                online=True,
                connected=False,
                addresses=("192.0.2.9",),
                port=47474,
            )
        ]
    )
    ctrl.floating_bubble.files_dropped.emit([f])
    assert picked == [([f], True)]
