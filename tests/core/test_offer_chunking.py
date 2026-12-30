"""Kiểm thử nâng giới hạn MAX_OFFER_FILES, cơ chế offer_chunk, lọc dự án và đóng gói .zip."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from teleport.app.sources import archive_sources_to_zip, prepare_sources
from teleport.core.blocks import BLOCK_SIZE
from teleport.core.framing import MAX_MESSAGE_SIZE, decode_body, decode_header, encode_message
from teleport.core.messages import (
    MAX_OFFER_FILES,
    ConnectionKind,
    FileEntry,
    MessageError,
    Offer,
    OfferAssembler,
    OfferChunk,
    check_message_kind,
    parse_message,
    split_offer_for_wire,
    to_dict,
)

TID = "a" * 32


def test_max_offer_files_is_one_million() -> None:
    assert MAX_OFFER_FILES == 1_000_000


def test_small_offer_stays_single_frame() -> None:
    entries = tuple(FileEntry(f"file_{i}.txt", i * 10, 1_700_000_000_000) for i in range(25))
    offer = Offer(TID, BLOCK_SIZE, entries)
    wire_msgs = split_offer_for_wire(offer)
    assert wire_msgs == (offer,)
    frame = encode_message(to_dict(wire_msgs[0]))
    assert len(frame) <= MAX_MESSAGE_SIZE


def test_large_offer_splits_and_reassembles_within_frame_limit() -> None:
    # 6.000 file với đường dẫn tương đối dài → vượt xa 512 KiB và cả trần 1 MiB nếu để 1 khung.
    entries = tuple(
        FileEntry(
            f"component_{i:05d}.tsx",
            1024 + i,
            1_700_000_000_000,
            rel_path=f"my_big_project/packages/module_{i // 50}/src/components/nested/component_{i:05d}.tsx",
        )
        for i in range(6000)
    )
    offer = Offer(TID, BLOCK_SIZE, entries, delta=True)
    wire_msgs = split_offer_for_wire(offer)
    assert len(wire_msgs) >= 2
    assert isinstance(wire_msgs[0], Offer)
    assert wire_msgs[0].manifest_chunks == len(wire_msgs) - 1
    assert wire_msgs[0].total_files == len(entries)
    assert wire_msgs[0].files == ()

    assembler = OfferAssembler()
    assembled: Offer | None = None
    for wire_msg in wire_msgs:
        check_message_kind(ConnectionKind.CONTROL, wire_msg)
        raw = encode_message(to_dict(wire_msg))
        body_len = decode_header(raw[:4])
        assert body_len <= MAX_MESSAGE_SIZE
        parsed = parse_message(decode_body(raw[4:]))
        assert isinstance(parsed, Offer | OfferChunk)
        assembled = assembler.feed(parsed)

    assert assembled == offer


def test_offer_assembler_rejects_out_of_order_and_mismatch() -> None:
    entries = tuple(FileEntry(f"file_name_{i:04d}.txt", 1, 1000) for i in range(60))
    offer = Offer(TID, BLOCK_SIZE, entries)
    wire_msgs = split_offer_for_wire(offer, max_frame_bytes=1024)
    assert len(wire_msgs) >= 3

    asm = OfferAssembler()
    assert asm.feed(wire_msgs[0]) is None
    with pytest.raises(MessageError):
        asm.feed(wire_msgs[2])  # nhảy cóc chunk_index = 1


def test_prepare_sources_exclude_project_junk_keeps_git(tmp_path: Path) -> None:
    proj = tmp_path / "demo_repo"
    (proj / ".git" / "objects").mkdir(parents=True)
    (proj / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (proj / "node_modules" / "pkg").mkdir(parents=True)
    (proj / "node_modules" / "pkg" / "index.js").write_text("module.exports = 1;\n", encoding="utf-8")
    (proj / ".venv" / "Lib").mkdir(parents=True)
    (proj / ".venv" / "Lib" / "site.py").write_text("x = 1\n", encoding="utf-8")
    (proj / "__pycache__").mkdir(parents=True)
    (proj / "__pycache__" / "app.cpython-314.pyc").write_bytes(b"\x00\x01")

    full = prepare_sources([proj], allow_dirs=True, exclude_project_junk=False)
    filtered = prepare_sources([proj], allow_dirs=True, exclude_project_junk=True)

    full_rels = {s.entry.rel_path for s in full}
    filtered_rels = {s.entry.rel_path for s in filtered}
    assert "demo_repo/node_modules/pkg/index.js" in full_rels
    assert "demo_repo/.venv/Lib/site.py" in full_rels
    assert "demo_repo/node_modules/pkg/index.js" not in filtered_rels
    assert "demo_repo/.venv/Lib/site.py" not in filtered_rels
    assert "demo_repo/__pycache__/app.cpython-314.pyc" not in filtered_rels
    assert "demo_repo/.git/HEAD" in filtered_rels
    assert "demo_repo/src/app.py" in filtered_rels


def test_archive_sources_to_zip_bundles_project_cleanly(tmp_path: Path) -> None:
    proj = tmp_path / "my_app"
    (proj / "src").mkdir(parents=True)
    (proj / "src" / "main.py").write_bytes(b"print(42)\n")
    (proj / "node_modules" / "a").mkdir(parents=True)
    (proj / "node_modules" / "a" / "x.js").write_text("1", encoding="utf-8")

    out_zip = tmp_path / "out" / "my_app.zip"
    archive_sources_to_zip([proj], out_zip, exclude_project_junk=True)
    assert out_zip.is_file()
    with zipfile.ZipFile(out_zip, "r") as zf:
        names = set(zf.namelist())
        assert "my_app/src/main.py" in names
        assert "my_app/node_modules/a/x.js" not in names
        assert zf.read("my_app/src/main.py") == b"print(42)\n"


def test_accept_excluded_indices_roundtrip_and_mutual_exclusion() -> None:
    from teleport.core.messages import Accept

    msg = Accept(TID, excluded_indices=(1, 5, 99_999))
    wire = to_dict(msg)
    assert wire == {"type": "accept", "transfer_id": TID, "excluded_indices": [1, 5, 99_999]}
    assert parse_message(wire) == msg

    with pytest.raises(MessageError):
        Accept(TID, file_indices=(0,), excluded_indices=(1,))


def test_transfer_engine_uses_excluded_indices_when_selecting_majority() -> None:
    from teleport.core.messages import Accept
    from teleport.core.transfer import TransferEngine, TransferKey
    from teleport.core.transfer_types import Direction, SendMessage

    dev_s = "a" * 32
    dev_r = "b" * 32
    entries = tuple(FileEntry(f"f{i:04d}.bin", 10, 1000) for i in range(100))
    offer = Offer(TID, BLOCK_SIZE, entries)

    recv_eng = TransferEngine(dev_r, receiving=True)
    recv_eng.control_up(dev_s, 1, True, 0.0)
    recv_eng.message(dev_s, 1, offer, 0.0)
    recv_eng.space_checked(dev_s, TID, None, None, 0.5)
    # Bỏ chọn đúng 1 tệp (index 42) trong 100 tệp → chọn 99 tệp (> 50).
    chosen = tuple(i for i in range(100) if i != 42)
    recv_eng.decide(dev_s, TID, True, 1.0, file_indices=chosen)
    actions = recv_eng.temp_created(dev_s, TID, 2.0)
    accepts = [a.message for a in actions if isinstance(a, SendMessage) and isinstance(a.message, Accept)]
    assert len(accepts) == 1
    assert accepts[0].file_indices is None
    assert accepts[0].excluded_indices == (42,)

    # Bên gửi nhận `Accept(excluded_indices=(42,))` phải hiểu đúng 99 tệp được chọn.
    send_eng = TransferEngine(dev_s, receiving=False)
    send_eng.control_up(dev_r, 1, False, 0.0)
    send_eng.send(dev_r, TID, entries, 0.0)
    send_eng.message(dev_r, 1, accepts[0], 1.0)
    infos = [t for t in send_eng.transfers() if t.key == TransferKey(dev_r, Direction.SEND, TID)]
    assert len(infos) == 1
    assert infos[0].total_bytes == 99 * 10


def test_prepare_sources_skips_open_probe_for_large_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from teleport.app import sources as sources_mod

    big = tmp_path / "big_dir"
    big.mkdir()
    for i in range(510):
        (big / f"f{i:04d}.txt").write_bytes(b"x")

    opened = 0
    orig_open = sources_mod._open_regular

    def _counting_open(path: Path):
        nonlocal opened
        opened += 1
        return orig_open(path)

    monkeypatch.setattr(sources_mod, "_open_regular", _counting_open)
    items = prepare_sources([big], allow_dirs=True)
    assert len(items) == 510
    assert opened == 0
