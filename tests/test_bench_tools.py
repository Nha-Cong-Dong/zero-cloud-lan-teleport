"""Kiểm thử đơn vị cho các hàm phân tích và thống kê trong công cụ đo D2/N2."""

from __future__ import annotations

import pytest

from tools.bench_d2_smb import (
    GiB,
    MiB,
    parse_size,
    parse_sizes,
    summarize_rounds,
    verify_robocopy_result,
)


def test_parse_size_and_parse_sizes():
    assert parse_size("100M") == 100 * MiB
    assert parse_size("1G") == GiB
    assert parse_size("5GiB") == 5 * GiB
    assert parse_size("2MB") == 2_000_000
    assert parse_sizes("100M,1G,5G") == [("100M", 100 * MiB), ("1G", GiB), ("5G", 5 * GiB)]
    with pytest.raises(ValueError):
        parse_size("0G")
    with pytest.raises(ValueError):
        parse_sizes(" , ")


def test_verify_robocopy_result_checks_exit_code_and_exact_size(tmp_path):
    dest = tmp_path / "bench.bin"
    assert verify_robocopy_result(1, 1024, dest) is False

    dest.write_bytes(b"a" * 512)
    assert verify_robocopy_result(1, 1024, dest) is False

    dest.write_bytes(b"a" * 1024)
    assert verify_robocopy_result(1, 1024, dest) is True
    assert verify_robocopy_result(0, 1024, dest) is True
    assert verify_robocopy_result(8, 1024, dest) is False
    assert verify_robocopy_result(16, 1024, dest) is False


def test_summarize_rounds_computes_median_p95_and_bounds():
    stats = summarize_rounds([10.0, 20.0, 30.0, 40.0, 100.0])
    assert stats["count"] == 5.0
    assert stats["min"] == 10.0
    assert stats["median"] == 30.0
    assert stats["p95"] == 100.0
    assert stats["max"] == 100.0

    even = summarize_rounds([10.0, 30.0])
    assert even["median"] == 20.0
