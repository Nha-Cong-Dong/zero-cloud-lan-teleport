"""Hệ thống âm thanh tương tác cho giao diện: tổng hợp PCM trong RAM và phát bất đồng bộ đa kênh.

Không dùng `QtMultimedia` hay thư viện âm thanh ngoài (`PySide6-Essentials` chỉ có nhân Qt và SVG),
nên toàn bộ 12 tín hiệu âm thanh được tổng hợp sẵn trong RAM dưới dạng WAV 16-bit 44,1 kHz (mono)
với thang âm trưởng ngũ cung ấm (quãng C5–D6), suy giảm hòa âm động theo thời gian, đường cong âm
lượng cảm nhận (perceptual curve), soft limiter và fade-in/out cosine >= 4 ms để không nổ "tách".

**Hai nhóm tín hiệu** (`SoundCue`):
- Nhóm thông báo (`NOTIFY_CUES`): phát ở `SoundMode.NOTIFY` và `SoundMode.FULL`, được phép phát cả
  khi cửa sổ chính đang ẩn ở khay hệ thống (`OFFER_INCOMING`, `MESSAGE_INCOMING`, `PAIR_SUCCESS`,
  `TRANSFER_DONE`, `SEND_DONE`, `GUEST_CONNECTED`, `ERROR_SOFT`).
- Nhóm tương tác (`TACTILE_CUES`): chỉ phát ở `SoundMode.FULL` và chỉ khi cửa sổ đang hiện, không
  thu nhỏ (`RADAR_PING`, `DEVICE_FOUND`, `DROP_LOCK`, `CLIPBOARD_SYNC`, `TOGGLE_TICK`).

**Chống làm phiền & An toàn**:
- Tôn trọng trạng thái Không làm phiền / Toàn màn hình trên Windows (`SHQueryUserNotificationState`).
- Cooldown riêng theo từng `SoundCue` để tránh dội âm khi nhiều sự kiện đến dồn dập.
- Bỏ qua khi nền tảng Qt là `offscreen` / `minimal` hoặc seam test `_silent` đang bật.
- Backend phát:
  - Windows: gọi trực tiếp `winmm.dll` (`waveOutOpen`/`waveOutWrite`) từ PCM trong RAM qua daemon
    thread, hỗ trợ đa kênh (tối đa 4 âm song song không cắt ngang nhau); dự phòng bằng `winsound`
    đồng bộ trong worker thread nếu thiết bị âm thanh từ chối `waveOut`.
  - macOS: `afplay` với tệp tạm theo mức âm lượng trong thư mục phiên.
  - Linux: tự dò `pw-play` -> `paplay` -> `aplay` với tệp tạm theo mức âm lượng.

Chỉ dùng thư viện chuẩn Python và `QGuiApplication` của PySide6; không import tầng trên.
"""

from __future__ import annotations

import atexit
import contextlib
import ctypes
import io
import logging
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

log = logging.getLogger(__name__)

SAMPLE_RATE = 44_100
DEFAULT_VOLUME = 70  # 0..100
MIN_VOLUME = 0
MAX_VOLUME = 100
_VOLUME_BUCKET = 5  # làm tròn bước 5% để cache gọn trong RAM
_MAX_CACHED_BUCKETS = 2  # giữ tối đa 2 mức âm lượng gần nhất trong RAM (bảo vệ N3)
_PLATFORMS_SILENT = frozenset({"offscreen", "minimal"})
_MAX_CONCURRENT_WIN = 4
_MAX_CONCURRENT_POSIX = 2


class SoundMode(StrEnum):
    """Mức âm thanh người dùng chọn trong Cài đặt › Giao diện."""

    OFF = "off"
    NOTIFY = "notify"
    FULL = "full"


DEFAULT_MODE = SoundMode.FULL


class SoundCue(StrEnum):
    """12 tín hiệu âm thanh của ZCL Teleport."""

    # Nhóm thông báo (chạy cả khi ẩn khay nếu mode != OFF)
    OFFER_INCOMING = "offer_incoming"
    MESSAGE_INCOMING = "message_incoming"
    PAIR_SUCCESS = "pair_success"
    TRANSFER_DONE = "transfer_done"
    SEND_DONE = "send_done"
    GUEST_CONNECTED = "guest_connected"
    ERROR_SOFT = "error_soft"

    # Nhóm tương tác (chỉ chạy ở mode FULL và khi cửa sổ đang hiện)
    RADAR_PING = "radar_ping"
    DEVICE_FOUND = "device_found"
    DROP_LOCK = "drop_lock"
    CLIPBOARD_SYNC = "clipboard_sync"
    TOGGLE_TICK = "toggle_tick"


NOTIFY_CUES: frozenset[SoundCue] = frozenset(
    {
        SoundCue.OFFER_INCOMING,
        SoundCue.MESSAGE_INCOMING,
        SoundCue.PAIR_SUCCESS,
        SoundCue.TRANSFER_DONE,
        SoundCue.SEND_DONE,
        SoundCue.GUEST_CONNECTED,
        SoundCue.ERROR_SOFT,
    }
)
TACTILE_CUES: frozenset[SoundCue] = frozenset(
    {
        SoundCue.RADAR_PING,
        SoundCue.DEVICE_FOUND,
        SoundCue.DROP_LOCK,
        SoundCue.CLIPBOARD_SYNC,
        SoundCue.TOGGLE_TICK,
    }
)

_COOLDOWNS: dict[SoundCue, float] = {
    SoundCue.OFFER_INCOMING: 0.6,
    SoundCue.MESSAGE_INCOMING: 0.35,
    SoundCue.PAIR_SUCCESS: 0.5,
    SoundCue.TRANSFER_DONE: 0.8,
    SoundCue.SEND_DONE: 0.6,
    SoundCue.GUEST_CONNECTED: 0.8,
    SoundCue.ERROR_SOFT: 0.5,
    SoundCue.RADAR_PING: 0.4,
    SoundCue.DEVICE_FOUND: 1.5,
    SoundCue.DROP_LOCK: 0.22,
    SoundCue.CLIPBOARD_SYNC: 0.35,
    SoundCue.TOGGLE_TICK: 0.06,
}

# Đặc tả nốt: (start_sec, duration_sec, freq_hz, rel_amp, harmonic2, harmonic3)
_NoteSpec = tuple[float, float, float, float, float, float]

_RECIPES: dict[SoundCue, tuple[float, tuple[_NoteSpec, ...]]] = {
    SoundCue.OFFER_INCOMING: (
        0.26,
        (
            (0.000, 0.130, 783.99, 0.82, 0.20, 0.05),  # G5 ấm
            (0.095, 0.165, 1046.50, 0.92, 0.16, 0.04),  # C6 mở
        ),
    ),
    SoundCue.MESSAGE_INCOMING: (
        0.095,
        (
            (0.000, 0.095, 880.00, 0.64, 0.14, 0.02),  # A5 bong bóng nhẹ
        ),
    ),
    SoundCue.PAIR_SUCCESS: (
        0.38,
        (
            (0.000, 0.170, 523.25, 0.78, 0.22, 0.06),  # C5
            (0.075, 0.190, 659.25, 0.84, 0.18, 0.05),  # E5
            (0.150, 0.230, 783.99, 0.94, 0.16, 0.04),  # G5
        ),
    ),
    SoundCue.TRANSFER_DONE: (
        0.34,
        (
            (0.000, 0.150, 659.25, 0.78, 0.18, 0.04),  # E5
            (0.090, 0.250, 987.77, 0.92, 0.15, 0.03),  # B5 trọn vẹn
        ),
    ),
    SoundCue.SEND_DONE: (
        0.22,
        (
            (0.000, 0.095, 783.99, 0.62, 0.14, 0.03),  # G5 thanh thoát
            (0.070, 0.150, 1174.66, 0.72, 0.12, 0.02),  # D6 nhẹ
        ),
    ),
    SoundCue.GUEST_CONNECTED: (
        0.21,
        (
            (0.000, 0.100, 587.33, 0.74, 0.18, 0.04),  # D5
            (0.070, 0.140, 880.00, 0.84, 0.15, 0.03),  # A5
        ),
    ),
    SoundCue.ERROR_SOFT: (
        0.23,
        (
            (0.000, 0.105, 293.66, 0.82, 0.22, 0.05),  # D4 trầm
            (0.095, 0.135, 220.00, 0.78, 0.24, 0.05),  # A3 êm
        ),
    ),
    SoundCue.RADAR_PING: (
        0.16,
        ((0.000, 0.160, 880.00, 0.50, 0.12, 0.02),),  # A5 sonar dịu
    ),
    SoundCue.DEVICE_FOUND: (
        0.08,
        ((0.000, 0.080, 659.25, 0.48, 0.14, 0.02),),  # E5 pop nhẹ
    ),
    SoundCue.DROP_LOCK: (
        0.065,
        ((0.000, 0.065, 523.25, 0.50, 0.18, 0.03),),  # C5 lock chắc tay
    ),
    SoundCue.CLIPBOARD_SYNC: (
        0.09,
        (
            (0.000, 0.040, 783.99, 0.44, 0.12, 0.00),
            (0.040, 0.050, 1046.50, 0.48, 0.10, 0.00),
        ),
    ),
    SoundCue.TOGGLE_TICK: (
        0.036,
        ((0.000, 0.036, 698.46, 0.34, 0.12, 0.00),),  # F5 tick siêu nhẹ
    ),
}


# ---- Trạng thái cấu hình -------------------------------------------------------------------------

_mode: SoundMode = DEFAULT_MODE
_volume: int = DEFAULT_VOLUME
_silent: bool = False
_shutting_down: bool = False
_last_played: dict[SoundCue, float] = {}
_wav_cache: dict[tuple[SoundCue, int], bytes] = {}
_cached_buckets: list[int] = []  # thứ tự LRU theo bucket âm lượng
_cache_lock = threading.Lock()
_linux_player: str | bool | None = False  # False = chưa dò
_temp_dir: Path | None = None
_atexit_registered: bool = False
_temp_writers: int = 0
_active_procs: list[subprocess.Popen[bytes]] = []
_proc_lock = threading.Lock()
_proc_cond = threading.Condition(_proc_lock)
_dll_lock = threading.Lock()
_win_sem = threading.Semaphore(_MAX_CONCURRENT_WIN)
_win_quns_fn: Any = False  # False = chưa nạp

_monotonic: Callable[[], float] = time.monotonic


def mode_from_setting(value: str | None) -> SoundMode:
    """Đổi giá trị lưu trong `settings.json` sang `SoundMode`; None hoặc lạ → `DEFAULT_MODE`."""
    if value is None:
        return DEFAULT_MODE
    try:
        return SoundMode(value)
    except ValueError:
        return DEFAULT_MODE


def volume_from_setting(value: int | None) -> int:
    """Đổi giá trị lưu sang int [0..100]; None hoặc ngoài khoảng → `DEFAULT_VOLUME`."""
    if value is None or type(value) is not int:
        return DEFAULT_VOLUME
    if not MIN_VOLUME <= value <= MAX_VOLUME:
        return DEFAULT_VOLUME
    return value


def current_mode() -> SoundMode:
    return _mode


def current_volume() -> int:
    return _volume


def set_preference(mode: SoundMode | str | None, volume: int | None = None) -> None:
    """Cập nhật chế độ và âm lượng hiện hành của module."""
    global _mode, _volume
    _mode = mode if isinstance(mode, SoundMode) else mode_from_setting(mode)
    if volume is not None:
        _volume = max(MIN_VOLUME, min(MAX_VOLUME, int(volume)))


def _force_silent(on: bool) -> None:
    """Seam test: chặn mọi lời gọi phát âm thật."""
    global _silent
    _silent = bool(on)


def _reset_for_tests() -> None:
    """Seam test: trả cấu hình về mặc định và xóa bộ nhớ chống dội."""
    global _mode, _volume, _silent, _shutting_down
    _mode = DEFAULT_MODE
    _volume = DEFAULT_VOLUME
    _silent = False
    _shutting_down = False
    _last_played.clear()


# ---- Tổng hợp WAV --------------------------------------------------------------------------------


def _quantize_volume(volume: int) -> int:
    clamped = max(MIN_VOLUME, min(MAX_VOLUME, int(volume)))
    if clamped == 0:
        return 0
    return max(_VOLUME_BUCKET, round(clamped / _VOLUME_BUCKET) * _VOLUME_BUCKET)


def _perceptual_gain(bucket: int) -> float:
    """Đường cong âm lượng cảm nhận theo tai người: mức thấp nhỏ mịn, không bị to đột ngột."""
    if bucket <= 0:
        return 0.0
    return ((bucket / 100.0) ** 1.6) * 0.50


def _encode_wav(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)
    return out.getvalue()


def _extract_pcm(wav_bytes: bytes) -> bytes:
    """Tách khối dữ liệu PCM thô từ WAV 16-bit mono."""
    if len(wav_bytes) >= 44 and wav_bytes[:4] == b"RIFF" and wav_bytes[36:40] == b"data":
        return wav_bytes[44:]
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        return wf.readframes(wf.getnframes())


def synthesize_wav(cue: SoundCue, volume: int = DEFAULT_VOLUME) -> bytes:
    """Tổng hợp dữ liệu WAV PCM 16-bit 44,1 kHz (mono) cho `cue` theo `volume` (0..100)."""
    cue = SoundCue(cue)
    bucket = _quantize_volume(volume)
    with _cache_lock:
        cached = _wav_cache.get((cue, bucket))
        if cached is not None:
            if bucket in _cached_buckets:
                _cached_buckets.remove(bucket)
            _cached_buckets.append(bucket)
            return cached

    total_sec, notes = _RECIPES[cue]
    total_samples = max(1, round(total_sec * SAMPLE_RATE))
    if bucket == 0:
        result = _encode_wav(b"\x00\x00" * total_samples)
    else:
        scale = _perceptual_gain(bucket)
        buf = [0.0] * total_samples
        attack = max(1, int(0.004 * SAMPLE_RATE))  # fade-in cosine >= 4 ms
        release = max(1, int(0.005 * SAMPLE_RATE))  # fade-out cosine >= 5 ms
        for start_sec, dur_sec, freq, rel_amp, h2, h3 in notes:
            i0 = max(0, round(start_sec * SAMPLE_RATE))
            length = max(attack + release + 1, round(dur_sec * SAMPLE_RATE))
            i1 = min(total_samples, i0 + length)
            decay_rate = 5.2 / max(dur_sec, 0.01)
            decay2 = decay_rate * 1.9
            decay3 = decay_rate * 3.1
            omega = 2.0 * math.pi * freq / SAMPLE_RATE
            for idx in range(i0, i1):
                local = idx - i0
                t = local / SAMPLE_RATE
                window = 1.0
                if local < attack:
                    window *= 0.5 * (1.0 - math.cos(math.pi * local / attack))
                tail = i1 - idx
                if tail < release:
                    window *= 0.5 * (1.0 - math.cos(math.pi * tail / release))
                phase = omega * local
                # Suy giảm hòa âm bậc cao nhanh hơn nốt cơ bản → chất âm ấm như marimba/bell
                sample = math.sin(phase) * math.exp(-decay_rate * t)
                if h2:
                    sample += h2 * math.sin(2.0 * phase) * math.exp(-decay2 * t)
                if h3:
                    sample += h3 * math.sin(3.0 * phase) * math.exp(-decay3 * t)
                buf[idx] += sample * rel_amp * window * scale

        # Soft limiter nhẹ bằng tanh để hợp âm nhiều nốt luôn tròn tiếng, không bị cắt cứng
        peak = max((abs(s) for s in buf), default=0.0)
        if peak > 0.88:
            drive = 1.15 / peak * 0.92
            inv_tanh = 1.0 / math.tanh(1.15)
            pcm = struct.pack(
                f"<{total_samples}h",
                *(max(-32767, min(32767, round(math.tanh(s * drive) * inv_tanh * 32767.0))) for s in buf),
            )
        else:
            pcm = struct.pack(
                f"<{total_samples}h",
                *(max(-32767, min(32767, round(s * 32767.0))) for s in buf),
            )
        result = _encode_wav(pcm)

    with _cache_lock:
        _wav_cache[(cue, bucket)] = result
        if bucket in _cached_buckets:
            _cached_buckets.remove(bucket)
        _cached_buckets.append(bucket)
        while len(_cached_buckets) > _MAX_CACHED_BUCKETS:
            evict = _cached_buckets.pop(0)
            for k in [key for key in _wav_cache if key[1] == evict]:
                _wav_cache.pop(k, None)
    return result


# ---- Kiểm tra DND (Windows) ----------------------------------------------------------------------


def _query_windows_dnd_state() -> int:
    """Trả mã `QUERY_USER_NOTIFICATION_STATE` của Windows (0 nếu lỗi hoặc không phải Windows)."""
    global _win_quns_fn
    if sys.platform != "win32":
        return 0
    if _win_quns_fn is False:
        with _dll_lock:
            if _win_quns_fn is False:
                try:
                    shell32 = ctypes.WinDLL("shell32")
                    fn = shell32.SHQueryUserNotificationState
                    fn.argtypes = [ctypes.POINTER(ctypes.c_int)]
                    fn.restype = ctypes.c_long
                    _win_quns_fn = fn
                except Exception:
                    _win_quns_fn = None
    quns_fn = _win_quns_fn
    if quns_fn is None:
        return 0
    state = ctypes.c_int(0)
    hr = int(quns_fn(ctypes.byref(state)))
    return state.value if hr >= 0 else 0


def _query_windows_dnd() -> bool:
    """True nếu Windows đang ở chế độ Không làm phiền / Toàn màn hình (`SHQueryUserNotificationState`)."""
    # 2=QUNS_BUSY, 3=QUNS_RUNNING_D3D_FULL_SCREEN, 4=QUNS_PRESENTATION_MODE, 7=QUNS_QUIET_TIME
    return _query_windows_dnd_state() in (2, 3, 4, 7)


def _default_is_dnd_active() -> bool:
    try:
        return _query_windows_dnd()
    except Exception:
        return False


_is_dnd_active: Callable[[], bool] = _default_is_dnd_active


def _is_dnd_blocking(cue: SoundCue) -> bool:
    """Kiểm tra DND theo ngữ cảnh: tôn trọng monkeypatch; trên Windows không để QUNS_BUSY chặn tactile."""
    if _is_dnd_active is not _default_is_dnd_active:
        return bool(_is_dnd_active())
    try:
        state = _query_windows_dnd_state()
    except Exception:
        return False
    if cue in TACTILE_CUES:
        # 4=QUNS_PRESENTATION_MODE, 7=QUNS_QUIET_TIME (không để QUNS_BUSY ở màn phụ chặn thao tác tay)
        return state in (4, 7)
    return state in (2, 3, 4, 7)


# ---- Backend phát Windows (winmm waveOut đa kênh + fallback winsound) ----------------------------


if sys.platform == "win32":

    class _WAVEFORMATEX(ctypes.Structure):
        _fields_ = [
            ("wFormatTag", ctypes.c_uint16),
            ("nChannels", ctypes.c_uint16),
            ("nSamplesPerSec", ctypes.c_uint32),
            ("nAvgBytesPerSec", ctypes.c_uint32),
            ("nBlockAlign", ctypes.c_uint16),
            ("wBitsPerSample", ctypes.c_uint16),
            ("cbSize", ctypes.c_uint16),
        ]

    class _WAVEHDR(ctypes.Structure):
        _fields_ = [
            ("lpData", ctypes.c_char_p),
            ("dwBufferLength", ctypes.c_uint32),
            ("dwBytesRecorded", ctypes.c_uint32),
            ("dwUser", ctypes.c_size_t),
            ("dwFlags", ctypes.c_uint32),
            ("dwLoops", ctypes.c_uint32),
            ("lpNext", ctypes.c_void_p),
            ("reserved", ctypes.c_size_t),
        ]

    _WAVE_FORMAT_PCM = 1
    _WAVE_MAPPER = 0xFFFFFFFF
    _CALLBACK_EVENT = 0x00050000
    _WHDR_DONE = 0x00000001
    _WAIT_OBJECT_0 = 0x00000000

    _winmm_dll: Any = None
    _kernel32_dll: Any = None

    def _get_win_audio_dlls() -> tuple[Any, Any]:
        global _winmm_dll, _kernel32_dll
        winmm = _winmm_dll
        kernel32 = _kernel32_dll
        if winmm is not None and kernel32 is not None:
            return winmm, kernel32
        with _dll_lock:
            if _winmm_dll is None or _kernel32_dll is None:
                loaded_winmm = ctypes.WinDLL("winmm")
                loaded_winmm.waveOutOpen.argtypes = [
                    ctypes.POINTER(ctypes.c_void_p),
                    ctypes.c_uint32,
                    ctypes.POINTER(_WAVEFORMATEX),
                    ctypes.c_size_t,
                    ctypes.c_size_t,
                    ctypes.c_uint32,
                ]
                loaded_winmm.waveOutOpen.restype = ctypes.c_uint32
                loaded_winmm.waveOutPrepareHeader.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(_WAVEHDR),
                    ctypes.c_uint32,
                ]
                loaded_winmm.waveOutPrepareHeader.restype = ctypes.c_uint32
                loaded_winmm.waveOutWrite.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(_WAVEHDR),
                    ctypes.c_uint32,
                ]
                loaded_winmm.waveOutWrite.restype = ctypes.c_uint32
                loaded_winmm.waveOutUnprepareHeader.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(_WAVEHDR),
                    ctypes.c_uint32,
                ]
                loaded_winmm.waveOutUnprepareHeader.restype = ctypes.c_uint32
                loaded_winmm.waveOutReset.argtypes = [ctypes.c_void_p]
                loaded_winmm.waveOutReset.restype = ctypes.c_uint32
                loaded_winmm.waveOutClose.argtypes = [ctypes.c_void_p]
                loaded_winmm.waveOutClose.restype = ctypes.c_uint32

                loaded_kernel32 = ctypes.WinDLL("kernel32")
                loaded_kernel32.CreateEventW.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_wchar_p,
                ]
                loaded_kernel32.CreateEventW.restype = ctypes.c_void_p
                loaded_kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
                loaded_kernel32.WaitForSingleObject.restype = ctypes.c_uint32
                loaded_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                loaded_kernel32.CloseHandle.restype = ctypes.c_int

                _kernel32_dll = loaded_kernel32
                _winmm_dll = loaded_winmm
            return _winmm_dll, _kernel32_dll

    def _play_windows_worker(wav_bytes: bytes) -> None:
        """Chạy trong daemon thread: phát PCM bằng `waveOut` (đa kênh) hoặc dự phòng `winsound`."""
        try:
            pcm = _extract_pcm(wav_bytes)
            if not pcm:
                return
            if _play_windows_waveout(pcm):
                return
            # Dự phòng an toàn: đồng bộ trên worker thread (không bao giờ kết hợp SND_MEMORY|SND_ASYNC)
            import winsound

            winsound.PlaySound(wav_bytes, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except Exception:
            log.debug("lỗi worker phát âm thanh Windows", exc_info=True)
        finally:
            _win_sem.release()

    def _play_windows_waveout(pcm: bytes) -> bool:
        try:
            winmm, kernel32 = _get_win_audio_dlls()
        except Exception:
            return False
        event = kernel32.CreateEventW(None, 0, 0, None)
        if not event:
            return False
        hwo = ctypes.c_void_p()
        wfx = _WAVEFORMATEX(
            wFormatTag=_WAVE_FORMAT_PCM,
            nChannels=1,
            nSamplesPerSec=SAMPLE_RATE,
            nAvgBytesPerSec=SAMPLE_RATE * 2,
            nBlockAlign=2,
            wBitsPerSample=16,
            cbSize=0,
        )
        opened = False
        prepared = False
        pcm_buf = ctypes.create_string_buffer(pcm, len(pcm))
        hdr = _WAVEHDR(
            lpData=ctypes.cast(pcm_buf, ctypes.c_char_p),
            dwBufferLength=len(pcm),
        )
        try:
            res = int(
                winmm.waveOutOpen(
                    ctypes.byref(hwo),
                    _WAVE_MAPPER,
                    ctypes.byref(wfx),
                    int(event),
                    0,
                    _CALLBACK_EVENT,
                )
            )
            if res != 0:
                return False
            opened = True
            res = int(winmm.waveOutPrepareHeader(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr)))
            if res != 0:
                return False
            prepared = True
            res = int(winmm.waveOutWrite(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr)))
            if res != 0:
                return False
            dur_ms = int((len(pcm) / (SAMPLE_RATE * 2)) * 1000.0)
            deadline = time.monotonic() + (max(300, dur_ms + 600) / 1000.0)
            while not _shutting_down and not (hdr.dwFlags & _WHDR_DONE):
                rem_ms = int((deadline - time.monotonic()) * 1000.0)
                if rem_ms <= 0:
                    break
                wait_res = int(kernel32.WaitForSingleObject(event, min(rem_ms, 100)))
                if wait_res not in (_WAIT_OBJECT_0, 0x00000102):  # WAIT_TIMEOUT
                    break
            return True
        except Exception:
            return False
        finally:
            if opened:
                if not (hdr.dwFlags & _WHDR_DONE):
                    with contextlib.suppress(Exception):
                        winmm.waveOutReset(hwo)
                if prepared:
                    with contextlib.suppress(Exception):
                        winmm.waveOutUnprepareHeader(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
                with contextlib.suppress(Exception):
                    winmm.waveOutClose(hwo)
            with contextlib.suppress(Exception):
                kernel32.CloseHandle(event)


# ---- Backend phát macOS / Linux & Dọn dẹp --------------------------------------------------------


def _cleanup_temp_dir() -> None:
    global _temp_dir, _shutting_down
    with _proc_cond:
        _shutting_down = True
        deadline_w = time.monotonic() + 0.5
        while _temp_writers > 0:
            rem_w = deadline_w - time.monotonic()
            if rem_w <= 0:
                break
            _proc_cond.wait(timeout=rem_w)
        procs = list(_active_procs)
        _active_procs.clear()
    for proc in procs:
        with contextlib.suppress(Exception):
            if proc.poll() is None:
                proc.terminate()
    deadline = time.monotonic() + 0.5
    still_running = False
    for proc in procs:
        with contextlib.suppress(Exception):
            if proc.poll() is None:
                rem = max(0.01, deadline - time.monotonic())
                try:
                    proc.wait(timeout=rem)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(Exception):
                        proc.kill()
                    with contextlib.suppress(Exception):
                        proc.wait(timeout=0.1)
                if proc.poll() is None:
                    still_running = True
    with _proc_lock:
        if still_running or _temp_writers > 0 or _active_procs:
            return
        d, _temp_dir = _temp_dir, None
    if d is not None:
        with contextlib.suppress(OSError):
            shutil.rmtree(d, ignore_errors=True)


def shutdown() -> None:
    """Dọn tài nguyên âm thanh khi đóng ứng dụng (dừng luồng phát và xóa thư mục tạm)."""
    _cleanup_temp_dir()


def _session_temp_dir() -> Path:
    global _temp_dir, _atexit_registered
    with _proc_lock:
        if _temp_dir is None:
            _temp_dir = Path(tempfile.mkdtemp(prefix="teleport-sfx-"))
            if not _atexit_registered:
                atexit.register(_cleanup_temp_dir)
                _atexit_registered = True
        return _temp_dir


def _find_linux_player() -> str | None:
    global _linux_player
    if _linux_player is False:
        with _dll_lock:
            if _linux_player is False:
                found: str | None = None
                for cmd in ("pw-play", "paplay", "aplay"):
                    path = shutil.which(cmd)
                    if path is not None:
                        found = path
                        break
                _linux_player = found
    player = _linux_player
    return player if isinstance(player, str) else None


def _write_temp_wav(cue: SoundCue, bucket: int, wav_bytes: bytes) -> Path:
    """Ghi nguyên tử tệp WAV theo `(cue, bucket)` để đổi âm lượng luôn phát đúng biên độ mới."""
    temp_dir = _session_temp_dir()
    wav_path = temp_dir / f"{cue.value}_v{bucket}.wav"
    if not wav_path.exists():
        tmp = temp_dir / f".{cue.value}_v{bucket}.{threading.get_ident()}.tmp"
        try:
            tmp.write_bytes(wav_bytes)
            with contextlib.suppress(OSError):
                tmp.chmod(0o600)
            os.replace(tmp, wav_path)
        except BaseException:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            raise
    return wav_path


def _reap_proc(proc: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(Exception):
        proc.wait()
    with _proc_lock, contextlib.suppress(ValueError):
        _active_procs.remove(proc)


def _default_play_backend(cue: SoundCue, wav_bytes: bytes, bucket: int = DEFAULT_VOLUME) -> None:
    global _temp_writers
    if _shutting_down:
        return
    if sys.platform == "win32":
        if not _win_sem.acquire(blocking=False):
            return
        try:
            threading.Thread(
                target=_play_windows_worker,
                args=(wav_bytes,),
                name="teleport-sfx-win",
                daemon=True,
            ).start()
        except Exception:
            _win_sem.release()
            raise
        return
    if sys.platform == "darwin":
        cmd = "/usr/bin/afplay"
    else:
        cmd = _find_linux_player() or ""
    if not cmd:
        return
    with _proc_lock:
        if _shutting_down:
            return
        _temp_writers += 1
    proc: subprocess.Popen[bytes] | None = None
    try:
        wav_path = _write_temp_wav(cue, bucket, wav_bytes)
        with _proc_lock:
            if _shutting_down:
                return
            alive = [p for p in _active_procs if p.poll() is None]
            while len(alive) >= _MAX_CONCURRENT_POSIX:
                oldest = alive.pop(0)
                with contextlib.suppress(Exception):
                    oldest.terminate()
            proc = subprocess.Popen(
                [cmd, str(wav_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            alive.append(proc)
            _active_procs[:] = alive
    finally:
        with _proc_cond:
            _temp_writers -= 1
            if _temp_writers == 0:
                _proc_cond.notify_all()
    if proc is not None:
        threading.Thread(target=_reap_proc, args=(proc,), name="teleport-sound-reap", daemon=True).start()


_play_backend: Callable[..., Any] = _default_play_backend


# ---- Cổng phát công khai -------------------------------------------------------------------------


def _qt_platform_silent() -> bool:
    try:
        app = QGuiApplication.instance()
        if app is None:
            return False
        return QGuiApplication.platformName() in _PLATFORMS_SILENT
    except Exception:
        return False


def _infer_window_visible() -> bool:
    """Tự suy luận trạng thái hiển thị thực của cửa sổ ứng dụng (visible và không thu nhỏ)."""
    try:
        app = QGuiApplication.instance()
        if not isinstance(app, QGuiApplication):
            return True
        windows = app.topLevelWindows()
        if not windows:
            return True
        for win in windows:
            if win.isVisible() and not (win.windowStates() & Qt.WindowState.WindowMinimized):
                return True
        return False
    except Exception:
        return True


def _invoke_backend(cue: SoundCue, wav: bytes, bucket: int) -> None:
    if _play_backend is _default_play_backend:
        _default_play_backend(cue, wav, bucket)
        return
    # Giữ tương thích với test cũ monkeypatch `_play_backend(cue, wav)` 2 tham số
    try:
        _play_backend(cue, wav, bucket)
    except TypeError:
        _play_backend(cue, wav)


def play(
    cue: SoundCue,
    *,
    force_preview: bool = False,
    window_visible: bool | None = None,
    volume_override: int | None = None,
) -> bool:
    """Phát tín hiệu `cue` nếu mọi điều kiện cho phép; trả True nếu đã gửi tới backend phát."""
    cue = SoundCue(cue)
    if _silent or _shutting_down or _qt_platform_silent():
        return False
    effective_volume = (
        max(MIN_VOLUME, min(MAX_VOLUME, int(volume_override))) if volume_override is not None else _volume
    )
    if effective_volume <= 0:
        return False
    if not force_preview:
        if _mode is SoundMode.OFF:
            return False
        visible = _infer_window_visible() if window_visible is None else bool(window_visible)
        if cue in TACTILE_CUES and (_mode is not SoundMode.FULL or not visible):
            return False
        if _is_dnd_blocking(cue):
            return False
        now = _monotonic()
        cooldown = _COOLDOWNS.get(cue, 0.35)
        last = _last_played.get(cue)
        if last is not None and now - last < cooldown:
            return False
        _last_played[cue] = now
    bucket = _quantize_volume(effective_volume)
    try:
        wav = synthesize_wav(cue, bucket)
        _invoke_backend(cue, wav, bucket)
    except Exception:
        log.debug("không phát được âm thanh %s", cue.value, exc_info=True)
        return False
    return True
