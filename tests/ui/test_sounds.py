"""Kiểm thử hệ thống âm thanh tương tác (`teleport.ui.sounds`, cài đặt `sound_mode`/`sound_volume`)."""

from __future__ import annotations

import io
import struct
import sys
import wave

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


def _wav_peak(raw: bytes) -> int:
    with wave.open(io.BytesIO(raw), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
    samples = struct.unpack(f"<{len(frames) // 2}h", frames)
    return max((abs(s) for s in samples), default=0)


def test_synthesize_wav_valid_pcm_for_all_cues():
    from teleport.ui import sounds

    assert len(sounds.SoundCue) == 12
    for cue in sounds.SoundCue:
        raw = sounds.synthesize_wav(cue, 70)
        assert raw[:4] == b"RIFF"
        assert raw[8:12] == b"WAVE"
        with wave.open(io.BytesIO(raw), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == sounds.SAMPLE_RATE
            frames = wf.readframes(wf.getnframes())
            assert len(frames) >= 100
            samples = struct.unpack(f"<{len(frames) // 2}h", frames)
            assert max(abs(s) for s in samples) > 0
            assert max(abs(s) for s in samples) <= 32767

    # Volume 0% tạo WAV im lặng; đường cong cảm nhận đảm bảo 30% nhỏ hơn rõ rệt so với 70%
    assert _wav_peak(sounds.synthesize_wav(sounds.SoundCue.TRANSFER_DONE, 0)) == 0
    peak_30 = _wav_peak(sounds.synthesize_wav(sounds.SoundCue.TRANSFER_DONE, 30))
    peak_70 = _wav_peak(sounds.synthesize_wav(sounds.SoundCue.TRANSFER_DONE, 70))
    assert 0 < peak_30 < peak_70 * 0.4

    # Giới hạn số bucket trong RAM cache (bảo vệ N3)
    for vol in (10, 25, 45, 65, 85):
        sounds.synthesize_wav(sounds.SoundCue.TOGGLE_TICK, vol)
    cached_buckets = {b for _, b in sounds._wav_cache}
    assert len(cached_buckets) <= sounds._MAX_CACHED_BUCKETS


def test_play_respects_mode_visibility_dnd_cooldown_and_volume_override(monkeypatch):
    from teleport.ui import sounds

    sounds._force_silent(False)
    monkeypatch.setattr(sounds, "_qt_platform_silent", lambda: False)
    monkeypatch.setattr(sounds, "_is_dnd_active", lambda: False)
    clock = [10.0]
    monkeypatch.setattr(sounds, "_monotonic", lambda: clock[0])
    played: list[tuple[sounds.SoundCue, int, int]] = []
    monkeypatch.setattr(
        sounds, "_play_backend", lambda cue, wav, bucket: played.append((cue, len(wav), bucket))
    )

    # Mặc định FULL: tactile phát khi cửa sổ đang hiện, chặn khi ẩn
    assert sounds.play(sounds.SoundCue.TOGGLE_TICK, window_visible=False) is False
    assert sounds.play(sounds.SoundCue.TOGGLE_TICK, window_visible=True) is True
    # Cooldown chặn gọi dồn
    assert sounds.play(sounds.SoundCue.TOGGLE_TICK, window_visible=True) is False
    clock[0] += 1.0
    assert sounds.play(sounds.SoundCue.TOGGLE_TICK, window_visible=True) is True

    # Chế độ NOTIFY: chặn tactile, vẫn cho notify dù cửa sổ ẩn
    sounds.set_preference(sounds.SoundMode.NOTIFY, 80)
    clock[0] += 2.0
    assert sounds.play(sounds.SoundCue.DROP_LOCK, window_visible=True) is False
    assert sounds.play(sounds.SoundCue.MESSAGE_INCOMING, window_visible=False) is True
    assert sounds.play(sounds.SoundCue.SEND_DONE, window_visible=False) is True

    # Chế độ OFF: chỉ force_preview=True mới phát, và volume=0 luôn im lặng
    sounds.set_preference(sounds.SoundMode.OFF, 80)
    clock[0] += 2.0
    assert sounds.play(sounds.SoundCue.OFFER_INCOMING) is False
    assert sounds.play(sounds.SoundCue.TRANSFER_DONE, force_preview=True) is True
    assert sounds.play(sounds.SoundCue.TRANSFER_DONE, force_preview=True, volume_override=0) is False

    # volume_override phát đúng bucket mong muốn mà không đổi cấu hình toàn cục
    played.clear()
    sounds.set_preference(sounds.SoundMode.FULL, 80)
    clock[0] += 2.0
    assert sounds.play(sounds.SoundCue.MESSAGE_INCOMING, volume_override=35) is True
    assert played[-1][2] == 35
    assert sounds.current_volume() == 80

    # DND hệ thống bật: chặn phát thường, vẫn cho preview
    monkeypatch.setattr(sounds, "_is_dnd_active", lambda: True)
    clock[0] += 2.0
    assert sounds.play(sounds.SoundCue.PAIR_SUCCESS) is False
    assert sounds.play(sounds.SoundCue.TRANSFER_DONE, force_preview=True) is True


def test_windows_dnd_policy_allows_tactile_on_quns_busy(monkeypatch):
    from teleport.ui import sounds

    monkeypatch.setattr(sounds, "_is_dnd_active", sounds._default_is_dnd_active)
    # QUNS_BUSY (2): chặn notify nhưng không chặn tactile khi người dùng đang thao tác trực tiếp
    monkeypatch.setattr(sounds, "_query_windows_dnd_state", lambda: 2)
    assert sounds._is_dnd_blocking(sounds.SoundCue.OFFER_INCOMING) is True
    assert sounds._is_dnd_blocking(sounds.SoundCue.TOGGLE_TICK) is False

    # QUNS_QUIET_TIME (7): chặn cả hai
    monkeypatch.setattr(sounds, "_query_windows_dnd_state", lambda: 7)
    assert sounds._is_dnd_blocking(sounds.SoundCue.OFFER_INCOMING) is True
    assert sounds._is_dnd_blocking(sounds.SoundCue.TOGGLE_TICK) is True


def test_temp_wav_cache_separates_volume_buckets(tmp_path, monkeypatch):
    from teleport.ui import sounds

    monkeypatch.setattr(sounds, "_session_temp_dir", lambda: tmp_path)
    wav40 = sounds.synthesize_wav(sounds.SoundCue.TRANSFER_DONE, 40)
    wav80 = sounds.synthesize_wav(sounds.SoundCue.TRANSFER_DONE, 80)
    assert len(wav40) == len(wav80)
    assert wav40 != wav80

    p40 = sounds._write_temp_wav(sounds.SoundCue.TRANSFER_DONE, 40, wav40)
    p80 = sounds._write_temp_wav(sounds.SoundCue.TRANSFER_DONE, 80, wav80)
    assert p40 != p80
    assert p40.read_bytes() == wav40
    assert p80.read_bytes() == wav80


@pytest.mark.skipif(sys.platform != "win32", reason="chỉ kiểm tra Win32 waveOut trên Windows")
def test_windows_waveout_handles_silent_pcm():
    import ctypes

    from teleport.ui import sounds

    # 10 ms PCM im lặng: xác minh winmm waveOut không ném lỗi (CI không có thiết bị âm thanh trả False)
    result = sounds._play_windows_waveout(b"\x00\x00" * 441)
    if ctypes.windll.winmm.waveOutGetNumDevs() > 0:
        assert result is True
    else:
        assert result is False


def test_appearance_section_sound_controls_and_preview(qtbot, monkeypatch):
    from teleport.ui import sounds
    from teleport.ui.appearance import AppearanceSection

    sec = AppearanceSection()
    qtbot.addWidget(sec)
    sec.set_loaded(True)
    sec.set_sound_mode(None)
    sec.set_sound_volume(None)

    assert sec.sound_mode_combo.currentData() == "full"
    assert sec.sound_volume_slider.value() == sounds.DEFAULT_VOLUME
    assert sec.sound_volume_label.text() == "70%"
    assert sec.sound_volume_row.isEnabled()
    assert sec.sound_preview_button.isEnabled()

    modes: list[object] = []
    volumes: list[object] = []
    sec.sound_mode_selected.connect(modes.append)
    sec.sound_volume_selected.connect(volumes.append)

    idx_notify = sec.sound_mode_combo.findData("notify")
    sec.sound_mode_combo.setCurrentIndex(idx_notify)
    sec.sound_mode_combo.activated.emit(idx_notify)
    assert modes == ["notify"]
    assert sec.sound_volume_row.isEnabled()

    idx_off = sec.sound_mode_combo.findData("off")
    sec.sound_mode_combo.setCurrentIndex(idx_off)
    sec.sound_mode_combo.activated.emit(idx_off)
    assert modes == ["notify", "off"]
    assert not sec.sound_volume_row.isEnabled()

    idx_full = sec.sound_mode_combo.findData("full")
    sec.sound_mode_combo.setCurrentIndex(idx_full)
    sec.sound_mode_combo.activated.emit(idx_full)
    assert modes == ["notify", "off", None]
    assert sec.sound_volume_row.isEnabled()

    played: list[tuple[sounds.SoundCue, bool, int | None]] = []
    monkeypatch.setattr(
        sounds,
        "play",
        lambda cue, **kw: (
            played.append((cue, bool(kw.get("force_preview")), kw.get("volume_override"))) or True
        ),
    )

    sec.sound_volume_slider.setValue(45)
    sec.sound_volume_slider.sliderReleased.emit()
    assert volumes == [45]
    assert sec.sound_volume_label.text() == "45%"
    # Thả thanh trượt phát phản hồi nhẹ ở mức âm lượng vừa chọn
    assert played == [(sounds.SoundCue.TOGGLE_TICK, True, 45)]

    played.clear()
    sec.sound_preview_button.click()
    QApplication.processEvents()
    assert played == [(sounds.SoundCue.TRANSFER_DONE, True, 45)]
    assert sec.sound_preview_button.focusPolicy() != Qt.FocusPolicy.NoFocus

    # Kéo về 0%: nút Nghe thử bị vô hiệu hóa và không phát
    sec.sound_volume_slider.setValue(0)
    assert not sec.sound_preview_button.isEnabled()


def test_toggle_switch_and_discover_rescan_emit_tactile_cues(qtbot, monkeypatch):
    from teleport.ui import sounds
    from teleport.ui.discover import DiscoverPage
    from teleport.ui.radar import DeviceListModel
    from teleport.ui.widgets_controls import ToggleSwitch

    played: list[sounds.SoundCue] = []
    monkeypatch.setattr(sounds, "play", lambda cue, **_kw: played.append(cue) or True)

    toggle = ToggleSwitch()
    qtbot.addWidget(toggle)
    toggle.show()
    # Thay đổi lập trình không phát tiếng
    toggle.setChecked(True)
    assert played == []
    # Người dùng bấm trực tiếp phát TOGGLE_TICK
    toggle.click()
    assert played == [sounds.SoundCue.TOGGLE_TICK]

    played.clear()
    page = DiscoverPage(DeviceListModel())
    qtbot.addWidget(page)
    page.show()
    page.rescan_button.click()
    assert sounds.SoundCue.RADAR_PING in played


def test_settings_roundtrip_sound_and_onboarding(tmp_path):
    from teleport.app.settings import Settings

    s = Settings(sound_mode="notify", sound_volume=40, onboarding_dismissed=True)
    s.save(tmp_path)
    loaded = Settings.load(tmp_path)
    assert loaded.sound_mode == "notify"
    assert loaded.sound_volume == 40
    assert loaded.onboarding_dismissed is True

    # Giá trị mặc định không ghi ra đĩa
    Settings().save(tmp_path)
    loaded_default = Settings.load(tmp_path)
    assert loaded_default.sound_mode is None
    assert loaded_default.sound_volume is None
    assert loaded_default.onboarding_dismissed is False


def test_volume_slider_click_jump_and_no_snap_back_while_dragging(qtbot, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from teleport.ui import sounds
    from teleport.ui.appearance import AppearanceSection

    monkeypatch.setattr(sounds, "play", lambda *_a, **_kw: True)
    sec = AppearanceSection()
    qtbot.addWidget(sec)
    sec.set_loaded(True)
    sec.show()
    qtbot.waitExposed(sec)

    slider = sec.sound_volume_slider
    emitted: list[object] = []
    sec.sound_volume_selected.connect(emitted.append)

    # Bấm chuột trái vào khoảng ~25% rãnh: nhảy thẳng tới gần 25% và bật isSliderDown
    QTest.mousePress(
        slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(32, slider.height() // 2)
    )
    assert slider.isSliderDown()
    dragged = slider.value()
    assert 10 <= dragged <= 35

    # Snapshot về giữa lúc đang kéo không được giật slider về giá trị cũ
    sec.set_sound_volume(70)
    assert slider.value() == dragged

    # Thả chuột lưu giá trị mới
    QTest.mouseRelease(
        slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(32, slider.height() // 2)
    )
    assert not slider.isSliderDown()
    assert emitted == [dragged]

    # force=True (hoàn tác do lỗi lưu) vẫn đặt lại được kể cả khi debounce đang chạy
    sec.set_sound_volume(70, force=True)
    assert slider.value() == 70


def test_combobox_popup_is_rounded_and_translucent(qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from teleport.ui import theme
    from teleport.ui.appearance import AppearanceSection

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme.apply(app)

    css = theme.stylesheet(False)
    assert f'QFrame[{theme.COMBO_POPUP_PROPERTY}="true"]' in css
    assert f'QAbstractItemView[{theme.COMBO_POPUP_VIEW_PROPERTY}="true"]' in css
    assert f'QAbstractItemView[{theme.COMBO_POPUP_VIEW_PROPERTY}="true"]::item' in css

    sec = AppearanceSection()
    qtbot.addWidget(sec)
    sec.set_loaded(True)
    sec.show()
    qtbot.waitExposed(sec)

    combo = sec.language_combo
    combo.showPopup()
    qtbot.wait(30)
    popup = combo.view().window()
    assert popup.property(theme.COMBO_POPUP_PROPERTY) == "true"
    assert combo.view().property(theme.COMBO_POPUP_VIEW_PROPERTY) == "true"
    assert popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    combo.hidePopup()


@pytest.mark.skipif(sys.platform != "win32", reason="chỉ kiểm tra khóa khởi tạo DLL trên Windows")
def test_win_audio_dlls_double_checked_locking_thread_safe(monkeypatch):
    import ctypes
    import threading
    import time
    from unittest.mock import MagicMock

    from teleport.ui import sounds

    orig_winmm = sounds._winmm_dll
    orig_k32 = sounds._kernel32_dll
    loaded: list[str] = []
    loaded_lock = threading.Lock()

    def _fake_windll(name: str):
        time.sleep(0.01)
        with loaded_lock:
            loaded.append(name)
        return MagicMock(name=f"dll_{name}")

    try:
        monkeypatch.setattr(sounds, "_winmm_dll", None)
        monkeypatch.setattr(sounds, "_kernel32_dll", None)
        monkeypatch.setattr(ctypes, "WinDLL", _fake_windll)

        barrier = threading.Barrier(8)
        results: list[tuple[object, object]] = []
        res_lock = threading.Lock()

        def _worker() -> None:
            barrier.wait()
            pair = sounds._get_win_audio_dlls()
            with res_lock:
                results.append(pair)

        threads = [threading.Thread(target=_worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        assert len(results) == 8
        assert all(w is not None and k is not None for w, k in results)
        assert len({id(w) for w, _ in results}) == 1
        assert len({id(k) for _, k in results}) == 1
        assert loaded.count("winmm") == 1
        assert loaded.count("kernel32") == 1
    finally:
        sounds._winmm_dll = orig_winmm
        sounds._kernel32_dll = orig_k32


def test_session_temp_dir_thread_safe_and_cleanup_respects_active_procs(tmp_path, monkeypatch):
    import threading

    from teleport.ui import sounds

    orig_temp_dir = sounds._temp_dir
    orig_atexit = sounds._atexit_registered
    created: list[str] = []

    def _fake_mkdtemp(prefix: str = "") -> str:
        d = tmp_path / f"{prefix}{len(created)}"
        d.mkdir()
        created.append(str(d))
        return str(d)

    try:
        monkeypatch.setattr(sounds, "_temp_dir", None)
        monkeypatch.setattr(sounds, "_atexit_registered", True)
        monkeypatch.setattr(sounds.tempfile, "mkdtemp", _fake_mkdtemp)

        barrier = threading.Barrier(8)
        dirs: list[object] = []
        lock = threading.Lock()

        def _worker() -> None:
            barrier.wait()
            d = sounds._session_temp_dir()
            with lock:
                dirs.append(d)

        threads = [threading.Thread(target=_worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        assert len(dirs) == 8
        assert len(set(dirs)) == 1
        assert len(created) == 1
        temp_dir = sounds._temp_dir
        assert temp_dir is not None and temp_dir.exists()

        # Tiến trình vẫn còn sống (không dừng sau kill) -> không xóa thư mục đang phát.
        class _StubbornProc:
            def __init__(self) -> None:
                self.terminated = False
                self.killed = False

            def poll(self) -> int | None:
                return None

            def terminate(self) -> None:
                self.terminated = True

            def wait(self, timeout: float | None = None) -> int:
                del timeout
                raise sounds.subprocess.TimeoutExpired("player", 0.01)

            def kill(self) -> None:
                self.killed = True

        stubborn = _StubbornProc()
        with sounds._proc_lock:
            sounds._active_procs.append(stubborn)  # type: ignore[arg-type]
        sounds._cleanup_temp_dir()
        assert stubborn.terminated and stubborn.killed
        assert temp_dir.exists()
        assert sounds._temp_dir == temp_dir

        # Khi tiến trình kết thúc bình thường -> xóa sạch thư mục tạm.
        class _CleanProc:
            def __init__(self) -> None:
                self._done = False
                self.waited = False

            def poll(self) -> int | None:
                return 0 if self._done else None

            def terminate(self) -> None:
                pass

            def wait(self, timeout: float | None = None) -> int:
                del timeout
                self.waited = True
                self._done = True
                return 0

        clean = _CleanProc()
        with sounds._proc_lock:
            sounds._active_procs.append(clean)  # type: ignore[arg-type]
        sounds._cleanup_temp_dir()
        assert clean.waited
        assert not temp_dir.exists()
        assert sounds._temp_dir is None
    finally:
        sounds._temp_dir = orig_temp_dir
        sounds._atexit_registered = orig_atexit
        sounds._reset_for_tests()
