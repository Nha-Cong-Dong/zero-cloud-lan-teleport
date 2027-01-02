"""Nén luồng thích ứng theo khối (`zstd-v1`, sans-IO thuần).

Dùng bộ nén Zstandard có sẵn trong thư viện chuẩn Python 3.14 (`compression.zstd`) qua
`importlib` để giữ tương thích kiểu tĩnh với `python_version = "3.12"` và không kéo thêm
phụ thuộc ngoài. Khi chạy trên Python < 3.14 không có `compression.zstd`, `ZSTD_AVAILABLE`
là False và giao thức tự động không quảng bá `zstd-v1`.
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any

from teleport.core.blocks import BLOCK_SIZE, BlockError


def _load_zstd_module() -> Any | None:
    try:
        return importlib.import_module("compression.zstd")
    except Exception:
        return None


_ZSTD: Any | None = _load_zstd_module()
ZSTD_AVAILABLE: bool = _ZSTD is not None

MIN_COMPRESS_SIZE = 4096  # < 4 KiB không đáng tốn chi phí nén
MAX_COMPRESSED_RATIO = 0.90  # chỉ gửi khung nén khi nhỏ hơn tối thiểu 10%
DEFAULT_ZSTD_LEVEL = 1  # tốc độ cao, phù hợp LAN Wi-Fi

INCOMPRESSIBLE_EXTS: frozenset[str] = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".heic",
        ".heif",
        ".gif",
        ".avif",
        ".mp4",
        ".mkv",
        ".mov",
        ".avi",
        ".webm",
        ".m4v",
        ".mp3",
        ".aac",
        ".m4a",
        ".ogg",
        ".opus",
        ".flac",
        ".zip",
        ".7z",
        ".rar",
        ".gz",
        ".tgz",
        ".bz2",
        ".xz",
        ".zst",
        ".lz4",
        ".apk",
        ".ipa",
        ".aab",
        ".jar",
        ".whl",
        ".pdf",
        ".docx",
        ".xlsx",
        ".pptx",
        ".dmg",
        ".iso",
    }
)


def should_try_compress(filename: str, size: int) -> bool:
    """Có nên thử nén cho tệp `(filename, size)` không."""
    if not ZSTD_AVAILABLE or size < MIN_COMPRESS_SIZE:
        return False
    ext = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
    return ext not in INCOMPRESSIBLE_EXTS


def compress_block(
    data: bytes | bytearray | memoryview,
    *,
    level: int = DEFAULT_ZSTD_LEVEL,
) -> bytes | None:
    """Nén một khối dữ liệu bằng zstd; trả `bytes` nếu tiết kiệm ≥ 10%, ngược lại trả `None`."""
    if _ZSTD is None:
        return None
    raw_len = len(data)
    if raw_len < MIN_COMPRESS_SIZE or raw_len > BLOCK_SIZE:
        return None
    out: bytes = _ZSTD.compress(data, level=level)
    if 1 <= len(out) < raw_len and len(out) <= int(raw_len * MAX_COMPRESSED_RATIO):
        return out
    return None


_MAX_WINDOW_LOG = 20  # 1 MiB (= BLOCK_SIZE); chặn cửa sổ giải nén quá cỡ (libzstd windowLog)


def decompress_block(data: bytes | bytearray | memoryview, expected_len: int) -> bytes:
    """Giải nén một khối zstd an toàn với trần `expected_len` (≤ `BLOCK_SIZE`).

    Ném `BlockError` nếu dữ liệu hỏng, vượt trần hoặc kích thước giải nén khác `expected_len`.
    """
    if _ZSTD is None:
        raise BlockError("máy này không hỗ trợ giải nén zstd-v1")
    if type(expected_len) is not int or not 1 <= expected_len <= BLOCK_SIZE:
        raise BlockError(f"kích thước giải nén kỳ vọng không hợp lệ: {expected_len}")
    try:
        # Dùng ZstdDecompressor với max_length và window_log_max để chặn decompression bomb.
        decompressor_param = getattr(_ZSTD, "DecompressionParameter", None)
        if decompressor_param is not None and hasattr(decompressor_param, "window_log_max"):
            decompressor = _ZSTD.ZstdDecompressor(
                options={decompressor_param.window_log_max: _MAX_WINDOW_LOG}
            )
        else:
            decompressor = _ZSTD.ZstdDecompressor()
        plain: bytes = decompressor.decompress(data, max_length=expected_len + 1)
    except Exception as e:
        raise BlockError("dữ liệu khối nén zstd hỏng") from e
    if len(plain) != expected_len or not decompressor.eof:
        raise BlockError(f"kích thước sau giải nén zstd ({len(plain)}) khác kỳ vọng ({expected_len})")
    return plain


class AdaptiveCompressor:
    """Bộ nén thích ứng theo từng tệp: probe khối đầu, nếu nén kém thì bỏ qua cả tệp đó."""

    def __init__(self, files: Sequence[tuple[str, int]], *, level: int = DEFAULT_ZSTD_LEVEL) -> None:
        self._level = level
        # True = được phép thử nén, False = đã xác định không đáng nén
        self._eligible: list[bool] = [should_try_compress(name, size) for name, size in files]
        self._probed: list[bool] = [False] * len(files)

    def try_compress(self, file_index: int, payload: bytes | bytearray | memoryview) -> bytes | None:
        """Thử nén khối của `file_index`; trả `bytes` đã nén hoặc `None` để gửi thô."""
        if not ZSTD_AVAILABLE or not (0 <= file_index < len(self._eligible)):
            return None
        if not self._eligible[file_index]:
            return None
        compressed = compress_block(payload, level=self._level)
        if not self._probed[file_index]:
            self._probed[file_index] = True
            if compressed is None:
                # Khối đầu không đạt ngưỡng tiết kiệm -> tắt nén cho phần còn lại của tệp.
                self._eligible[file_index] = False
        return compressed
