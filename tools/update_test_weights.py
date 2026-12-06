"""Cập nhật bảng trọng số `_FILE_WEIGHTS` trong `tests/conftest.py` từ JUnit XML của pytest.

Chạy đo thời gian thực trên Windows:
    $env:QT_QPA_PLATFORM = "offscreen"
    python -m pytest -q --junitxml=ui.xml tests/ui tests/packaging
    python -m pytest -q -n 4 --dist loadgroup -m "not heavy" `
        --ignore=tests/ui --ignore=tests/packaging --junitxml=core.xml
    python tools/update_test_weights.py --write ui.xml core.xml
"""

from __future__ import annotations

import argparse
import collections
import re
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = REPO_ROOT / "tests"
CONFTEST_PATH = TESTS_DIR / "conftest.py"
BEGIN_MARKER = "# BEGIN _FILE_WEIGHTS"
END_MARKER = "# END _FILE_WEIGHTS"


class _FileResolver:
    """Ánh xạ thuộc tính `file` / `classname` của JUnit XML về đường dẫn POSIX `tests/.../*.py`."""

    def __init__(self, tests_dir: Path) -> None:
        self.all_files: set[str] = set()
        self.by_dotted: dict[str, str] = {}
        self.by_short_dotted: dict[str, list[str]] = collections.defaultdict(list)
        self.by_stem: dict[str, list[str]] = collections.defaultdict(list)

        for path in sorted(tests_dir.rglob("*.py")):
            rel = path.relative_to(tests_dir.parent).as_posix()
            self.all_files.add(rel)
            dotted = rel[:-3].replace("/", ".")
            self.by_dotted[dotted] = rel
            if dotted.startswith("tests."):
                self.by_short_dotted[dotted[len("tests.") :]].append(rel)
            self.by_stem[path.stem].append(rel)

    def resolve(self, file_attr: str | None, classname: str | None, name: str | None = None) -> str:
        if file_attr:
            norm = file_attr.replace("\\", "/").lstrip("./")
            if norm in self.all_files:
                return norm
            if f"tests/{norm}" in self.all_files:
                return f"tests/{norm}"

        for candidate in (classname, name):
            if not candidate:
                continue
            parts = candidate.split(".")
            # Cắt dần hậu tố lớp/hàm lồng nhau từ phải sang trái để tìm module `tests/...`.
            for end in range(len(parts), 0, -1):
                prefix = ".".join(parts[:end])
                if prefix in self.by_dotted:
                    return self.by_dotted[prefix]
                short_hits = self.by_short_dotted.get(prefix)
                if short_hits and len(short_hits) == 1:
                    return short_hits[0]
            stem = parts[0]
            stem_hits = self.by_stem.get(stem)
            if stem_hits and len(stem_hits) == 1:
                return stem_hits[0]

        raise ValueError(
            f"Không ánh xạ được ca test về file trong tests/: file={file_attr!r}, "
            f"classname={classname!r}, name={name!r}"
        )


def parse_junit_files(
    xml_paths: list[Path], resolver: _FileResolver
) -> tuple[dict[str, float], dict[str, int]]:
    """Đọc các file JUnit XML; trả về `(tổng_giây_theo_file, số_ca_theo_file)`."""
    durations: dict[str, float] = collections.defaultdict(float)
    counts: dict[str, int] = collections.defaultdict(int)

    for xml_path in xml_paths:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        for tc in root.iter("testcase"):
            rel_path = resolver.resolve(
                tc.attrib.get("file"), tc.attrib.get("classname"), tc.attrib.get("name")
            )
            elapsed = float(tc.attrib.get("time") or 0.0)
            durations[rel_path] += elapsed
            counts[rel_path] += 1

    return dict(durations), dict(counts)


def build_weights(durations: dict[str, float], min_weight: int) -> dict[str, int]:
    """Đổi thời gian (giây) sang trọng số `0,1 s`, lọc dưới ngưỡng và sắp giảm dần."""
    raw = {path: max(1, round(sec * 10)) for path, sec in durations.items()}
    kept = [(path, w) for path, w in raw.items() if w >= min_weight]
    kept.sort(key=lambda item: (-item[1], item[0]))
    return dict(kept)


def format_weights_block(weights: dict[str, int]) -> str:
    lines = ["_FILE_WEIGHTS: dict[str, int] = {"]
    for path, weight in weights.items():
        lines.append(f'    "{path}": {weight},')
    lines.append("}")
    return "\n".join(lines)


def update_conftest(conftest_path: Path, weights: dict[str, int]) -> None:
    text = conftest_path.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"({re.escape(BEGIN_MARKER)}\r?\n).*?(\r?\n{re.escape(END_MARKER)})",
        re.DOTALL,
    )
    if not pattern.search(text):
        raise ValueError(f"Không tìm thấy cặp marker {BEGIN_MARKER!r} / {END_MARKER!r} trong {conftest_path}")
    block = format_weights_block(weights)
    updated = pattern.sub(lambda m: f"{m.group(1)}{block}{m.group(2)}", text, count=1)
    conftest_path.write_text(updated, encoding="utf-8")


def simulate_shards(
    durations: dict[str, float],
    counts: dict[str, int],
    weights: dict[str, int],
    total_shards: int,
) -> list[tuple[int, float, int]]:
    """Mô phỏng phép chia `_Shard` trên `tests/ui` + `tests/packaging` theo thời gian thực."""
    ui_pkg_files = [p for p in counts if p.startswith(("tests/ui/", "tests/packaging/"))]
    shard_weights = [0] * total_shards
    shard_seconds = [0.0] * total_shards
    shard_files = [0] * total_shards

    def _w(p: str) -> int:
        return weights.get(p, counts[p])

    for path in sorted(ui_pkg_files, key=lambda p: (-_w(p), p)):
        idx = shard_weights.index(min(shard_weights))
        shard_weights[idx] += _w(path)
        shard_seconds[idx] += durations.get(path, 0.0)
        shard_files[idx] += 1

    return list(zip(shard_weights, shard_seconds, shard_files, strict=True))


def _print_top(title: str, durations: dict[str, float], counts: dict[str, int], limit: int) -> None:
    print(f"\n=== {title} (top {limit}) ===")
    items = sorted(durations.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    for path, sec in items:
        print(f"  {sec:7.2f}s  ({counts.get(path, 0):3d} ca)  {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tính và cập nhật _FILE_WEIGHTS từ JUnit XML.")
    parser.add_argument("xml_files", nargs="+", type=Path, help="Các file JUnit XML do pytest xuất ra.")
    parser.add_argument(
        "--write",
        action="store_true",
        help="Ghi đè khối _FILE_WEIGHTS trong tests/conftest.py.",
    )
    parser.add_argument(
        "--min-weight",
        type=int,
        default=5,
        help="Ngưỡng trọng số tối thiểu (đơn vị 0,1 s; mặc định 5 = 0,5 s).",
    )
    parser.add_argument("--top", type=int, default=15, help="Số file chậm nhất hiển thị mỗi nhóm.")
    parser.add_argument("--shards", type=int, default=3, help="Số shard mô phỏng cho ui + packaging.")
    args = parser.parse_args()

    resolver = _FileResolver(TESTS_DIR)
    durations, counts = parse_junit_files(args.xml_files, resolver)
    weights = build_weights(durations, args.min_weight)

    print(f"Tổng file đo được: {len(durations)}, tổng ca test: {sum(counts.values())}")
    print(f"Số file đưa vào _FILE_WEIGHTS (>= {args.min_weight / 10:.1f}s): {len(weights)}")

    ui_dur = {p: s for p, s in durations.items() if p.startswith(("tests/ui/", "tests/packaging/"))}
    core_dur = {p: s for p, s in durations.items() if not p.startswith(("tests/ui/", "tests/packaging/"))}
    if ui_dur:
        _print_top("UI & Packaging", ui_dur, counts, args.top)
        shards = simulate_shards(durations, counts, weights, args.shards)
        print(f"\n=== Mô phỏng {args.shards} shard Windows (UI + Packaging) ===")
        for idx, (w, sec, nfiles) in enumerate(shards, start=1):
            print(f"  Shard {idx}/{args.shards}: {sec:6.2f}s thực (trọng số {w}, {nfiles} file)")
        secs = [s for _, s, _ in shards]
        if secs:
            print(f"  Độ lệch max - min: {max(secs) - min(secs):.2f}s")
    if core_dur:
        _print_top("Core / App / Net / Trust / CLI", core_dur, counts, args.top)

    if args.write:
        update_conftest(CONFTEST_PATH, weights)
        print(f"\nĐã cập nhật {CONFTEST_PATH} ({len(weights)} mục).")
    else:
        print("\n--- Khối _FILE_WEIGHTS đề xuất ---")
        print(format_weights_block(weights))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
