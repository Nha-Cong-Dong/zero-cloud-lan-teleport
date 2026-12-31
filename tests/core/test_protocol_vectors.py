"""Kiểm thử chéo bộ vector giao thức protocol v1 ở tầng lõi (sans-IO)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest

from teleport.core.bitfield import Bitfield
from teleport.core.blocks import (
    STREAM_BLOCK_HEADER,
    STREAM_BLOCK_TYPE,
    BlockError,
    block_count,
    block_length,
    check_block,
    check_stream_block,
    check_swarm_block,
    pack_header,
    pack_stream_header,
    pack_swarm_header,
    parse_header,
    parse_stream_header,
    parse_swarm_header,
)
from teleport.core.clipboard import (
    ClipAssembler,
    ClipReady,
    image_fingerprint,
    is_sensitive,
    normalize_text,
    split_clip,
    text_fingerprint,
)
from teleport.core.delta import (
    decode_delta_index,
    delta_lookup_key,
    remaining_batches,
    sample_block_indices,
)
from teleport.core.discovery import (
    DiscoveryRecordError,
    ResolvedService,
    build_txt,
    filter_addresses,
    parse_service,
    truncate_txt_name,
)
from teleport.core.filenames import (
    OutgoingNameError,
    dedupe_offer_names,
    dedupe_offer_paths,
    fallback_filename,
    fit_filename,
    is_device_name,
    prepare_outgoing_name,
    prepare_outgoing_rel_path,
    sanitize_filename,
    sanitize_rel_path,
)
from teleport.core.framing import (
    FramingError,
    decode_body,
    decode_header,
    encode_message,
)
from teleport.core.merkle import MerkleStream, merkle_root
from teleport.core.messages import (
    _MESSAGE_TYPES,
    PROTOCOL_VERSION,
    MessageError,
    UnknownMessageType,
    WrongConnectionKind,
    check_message_kind,
    opening_kind,
    parse_message,
    to_dict,
)
from teleport.core.pairing_code import (
    check_commitment,
    format_code,
    make_commitment,
    pairing_code,
    proof_payload,
)
from teleport.core.receipts import canonical_payload_bytes, decode_receipt, encode_receipt

VECTOR_DIR = Path(__file__).resolve().parents[1] / "vectors" / "protocol_v1"


def _load(name: str) -> dict[str, Any]:
    return json.loads((VECTOR_DIR / name).read_text(encoding="utf-8"))


def test_framing_vectors() -> None:
    data = _load("framing.json")
    for case in data["valid"]:
        wire = bytes.fromhex(case["wire_hex"])
        if "objs" in case:
            rebuilt = b"".join(encode_message(obj) for obj in case["objs"])
            assert wire == rebuilt
            pos = 0
            decoded = []
            while pos < len(wire):
                ln = decode_header(wire[pos : pos + 4])
                decoded.append(decode_body(wire[pos + 4 : pos + 4 + ln]))
                pos += 4 + ln
            assert decoded == case["objs"]
        else:
            assert encode_message(case["obj"]) == wire
            ln = decode_header(wire[:4])
            assert decode_body(wire[4 : 4 + ln]) == case["obj"]

    for bad in data["invalid_headers"]:
        with pytest.raises(FramingError):
            decode_header(bytes.fromhex(bad["header_hex"]), max_size=bad["max_size"])

    for bad in data["invalid_bodies"]:
        with pytest.raises(FramingError):
            decode_body(bytes.fromhex(bad["body_hex"]))


_EXTENSION_MESSAGE_TYPES = frozenset(
    {
        "quick_open",
        "quick_ready",
        "quick_data_open",
        "relay_peers",
        "relay_frame",
        "relay_status",
        "sync_manifest_req",
        "sync_manifest_res",
        "sync_pull_req",
        "sync_delete_req",
        "sync_file_chunk",
    }
)


def test_messages_vectors_cover_all_types() -> None:
    data = _load("messages.json")
    assert data["protocol_version"] == PROTOCOL_VERSION

    all_types = set(_MESSAGE_TYPES.keys())
    assert all_types >= _EXTENSION_MESSAGE_TYPES
    seen_types = {case["type"] for case in data["valid"]}
    assert seen_types == all_types - _EXTENSION_MESSAGE_TYPES

    for case in data["valid"]:
        msg = parse_message(case["dict"])
        assert case["type"] == msg.TYPE
        wire = encode_message(to_dict(msg))
        assert wire.hex() == case["wire_hex"]
        kind = case.get("connection_kind")
        if kind == "opening":
            opening_kind(msg, has_client_cert=case["has_client_cert"])
        elif kind is not None:
            check_message_kind(kind, msg)

    for bad in data["invalid"]:
        exc_cls = UnknownMessageType if bad["error"] == "UnknownMessageType" else MessageError
        with pytest.raises(exc_cls):
            parse_message(bad["dict"])

    for wk in data["wrong_connection_kind"]:
        msg = parse_message(wk["dict"])
        with pytest.raises(WrongConnectionKind):
            if "has_client_cert" in wk:
                opening_kind(msg, has_client_cert=wk["has_client_cert"])
            else:
                check_message_kind(wk["connection_kind"], msg)


def test_blocks_vectors() -> None:
    data = _load("blocks.json")
    assert data["constants"]["STREAM_BLOCK_TYPE"] == STREAM_BLOCK_TYPE
    assert data["constants"]["STREAM_BLOCK_HEADER_SIZE"] == STREAM_BLOCK_HEADER.size
    for m in data["metrics"]:
        assert block_count(m["size"]) == m["block_count"]
        if "index" in m:
            assert block_length(m["size"], m["index"]) == m["block_length"]

    for h in data["valid_headers"]:
        packed = pack_header(h["index"], h["length"], bytes.fromhex(h["sha256_hex"]))
        assert packed.hex() == h["header_hex"]
        parsed = parse_header(packed)
        check_block(parsed, h["file_size"])

    for sh in data["valid_swarm_headers"]:
        packed = pack_swarm_header(
            sh["file_index"],
            sh["index"],
            sh["length"],
            bytes.fromhex(sh["sha256_hex"]),
        )
        assert packed.hex() == sh["header_hex"]
        parsed = parse_swarm_header(packed)
        check_swarm_block(parsed, sh["file_sizes"])

    for st in data["valid_stream_headers"]:
        packed = pack_stream_header(
            st["file_index"],
            st["index"],
            st["length"],
            bytes.fromhex(st["sha256_hex"]),
        )
        assert packed.hex() == st["header_hex"]
        parsed = parse_stream_header(packed)
        check_stream_block(parsed, st["file_sizes"])

    for bad in data["invalid_stream_headers"]:
        with pytest.raises(BlockError):
            parse_stream_header(bytes.fromhex(bad["header_hex"]))

    for bad in data["check_stream_block_errors"]:
        parsed = parse_stream_header(bytes.fromhex(bad["header_hex"]))
        with pytest.raises(BlockError):
            check_stream_block(parsed, bad["file_sizes"])

    for bad in data["invalid_headers"]:
        with pytest.raises(BlockError):
            parse_header(bytes.fromhex(bad["header_hex"]))

    for bad in data["check_block_errors"]:
        hdr = parse_header(bytes.fromhex(bad["header_hex"]))
        with pytest.raises(BlockError):
            check_block(hdr, bad["file_size"])


def test_merkle_vectors() -> None:
    data = _load("merkle.json")
    assert merkle_root(b"").hex() == data["empty_root_hex"]
    for case in data["cases"]:
        leaves = [bytes.fromhex(h) for h in case["leaves_hex"]]
        assert len(leaves) == case["leaf_count"]
        assert merkle_root(b"".join(leaves)).hex() == case["root_hex"]
        stream = MerkleStream()
        for leaf in leaves:
            stream.feed(leaf)
        assert stream.root().hex() == case["root_hex"]


def test_bitfield_vectors() -> None:
    data = _load("bitfield.json")
    for case in data["valid"]:
        bf = Bitfield(case["n"])
        for bit in case["set_bits"]:
            bf.set(bit)
        assert bf.to_bytes().hex() == case["bytes_hex"]
        assert bf.to_base64() == case["base64"]
        assert bf.all_set() is case["all_set"]
        assert list(bf.missing()) == case["missing"]
        assert Bitfield.from_base64(case["base64"], case["n"]) == bf

    for bad in data["invalid"]:
        with pytest.raises(ValueError):
            Bitfield.from_base64(bad["base64"], bad["n"])


def test_pairing_code_core_vectors() -> None:
    data = _load("pairing_code.json")
    doc = data["protocol_doc_vector"]
    n_a = bytes.fromhex(doc["nonce_initiator_hex"])
    n_b = bytes.fromhex(doc["nonce_responder_hex"])
    assert make_commitment(doc["fp_responder"], n_b) == doc["commitment_hex"]
    assert check_commitment(doc["fp_responder"], n_b, doc["commitment_hex"]) is True
    code = pairing_code(doc["fp_initiator"], doc["fp_responder"], n_a, n_b)
    assert code == doc["code"]
    assert format_code(code) == doc["formatted_code"]
    assert pairing_code(doc["fp_responder"], doc["fp_initiator"], n_a, n_b) == doc["swapped_roles_code"]
    assert pairing_code(doc["fp_initiator"], doc["fp_responder"], n_b, n_a) == doc["swapped_nonces_code"]
    assert (
        proof_payload(
            doc["fp_initiator"],
            doc["fp_responder"],
            n_a,
            doc["commitment_hex"],
        ).hex()
        == doc["proof_payload_hex"]
    )


def test_discovery_txt_vectors() -> None:
    data = _load("discovery_txt.json")
    for item in data["truncate_txt_name"]:
        assert truncate_txt_name(item["input"]) == item["expected"]
    for item in data["build_txt"]:
        assert build_txt(item["device_id"], item["name"], item["os"], stealth=item["stealth"]) == item["txt"]
    for item in data["filter_addresses"]:
        assert list(filter_addresses(item["input"], lan_only=item["lan_only"])) == item["expected"]
    for svc in data["parse_service_valid"]:
        raw_txt = {k.encode("ascii"): v.encode("utf-8") for k, v in svc["txt"].items()}
        parsed = parse_service(
            ResolvedService(svc["service_name"], raw_txt, svc["port"], tuple(svc["addresses"]))
        )
        assert parsed.device_id == svc["expected"]["device_id"]
        assert parsed.name == svc["expected"]["name"]
        assert parsed.os == svc["expected"]["os"]
        assert parsed.proto == svc["expected"]["proto"]
        assert parsed.port == svc["expected"]["port"]
        assert list(parsed.addresses) == svc["expected"]["addresses"]
    for svc in data["parse_service_invalid"]:
        raw_txt = {
            k.encode("ascii"): (None if v is None else v.encode("utf-8")) for k, v in svc["txt"].items()
        }
        with pytest.raises(DiscoveryRecordError):
            parse_service(ResolvedService(svc["service_name"], raw_txt, svc["port"], tuple(svc["addresses"])))


def test_filenames_vectors() -> None:
    data = _load("filenames.json")
    for item in data["sanitize_filename"]:
        assert sanitize_filename(item["input"]) == item["expected"]
    for item in data["sanitize_rel_path"]:
        assert sanitize_rel_path(item["input"], max_depth=item["max_depth"]) == item["expected"]
    for item in data["is_device_name"]:
        assert is_device_name(item["input"]) is item["expected"]
    for item in data["fit_and_fallback"]:
        if "fit" in item:
            assert fit_filename(item["input"], item["max_bytes"]) == item["fit"]
        if "fallback" in item:
            assert fallback_filename(item["input"]) == item["fallback"]
    assert dedupe_offer_names(data["dedupe_offer_names"]["input"]) == data["dedupe_offer_names"]["expected"]
    assert dedupe_offer_paths(data["dedupe_offer_paths"]["input"]) == data["dedupe_offer_paths"]["expected"]
    for item in data["prepare_outgoing_valid"]:
        if "name" in item:
            assert prepare_outgoing_name(item["name"]) == item["expected"]
        else:
            assert prepare_outgoing_rel_path(item["rel_path"]) == item["expected"]
    for item in data["prepare_outgoing_invalid"]:
        with pytest.raises(OutgoingNameError):
            if item["kind"] == "name":
                prepare_outgoing_name(item["input"])
            else:
                prepare_outgoing_rel_path(item["input"])


def test_clipboard_vectors() -> None:
    data = _load("clipboard_fp.json")
    for item in data["normalize_text"]:
        text = "".join(chr(cp) for cp in item["input_codepoints"])
        assert normalize_text(text) == item["expected"]

    for item in data["text_fingerprints"]:
        assert text_fingerprint(item["text"]) == item["sha256"]

    img = data["image_fingerprint"]
    assert (
        image_fingerprint(img["width"], img["height"], img["pixel_format"], bytes.fromhex(img["pixels_hex"]))
        == img["sha256"]
    )

    for item in data["is_sensitive"]:
        values = {k: bytes.fromhex(v) for k, v in item["dword_values_hex"].items()}
        assert is_sensitive(item["formats"], values.get) is item["expected"]

    for sc in data["split_clip"]:
        payload = sc["text"] if sc["kind"] == "text" else base64.b64decode(sc["png_base64"])
        msgs = split_clip(sc["clip_id"], sc["kind"], payload)
        assert [to_dict(m) for m in msgs] == sc["chunks"]
        asm = ClipAssembler()
        events = [ev for msg in msgs for ev in asm.feed("0123456789abcdef0123456789abcdef", msg, 1.0)]
        assert len(events) == 1 and isinstance(events[0], ClipReady)


def test_receipts_and_delta_core_vectors() -> None:
    data = _load("receipts.json")
    rec_raw = data["receipt"]["encoded_json_utf8"].encode("utf-8")
    rec = decode_receipt(rec_raw)
    assert canonical_payload_bytes(rec.payload).hex() == data["receipt"]["canonical_payload_hex"]
    assert encode_receipt(rec).decode("utf-8") == data["receipt"]["encoded_json_utf8"]

    delta = data["delta"]
    for item in delta["sample_block_indices"]:
        assert list(sample_block_indices(item["total_blocks"])) == item["expected"]
    for item in delta["remaining_batches"]:
        actual = [
            list(b)
            for b in remaining_batches(item["total_blocks"], item["probed"], batch_size=item["batch_size"])
        ]
        assert actual == item["expected"]
    for item in delta["delta_lookup_key"]:
        assert delta_lookup_key(item["name"], item["rel_path"]) == item["expected"]
    entries = decode_delta_index(delta["delta_index_json_utf8"].encode("utf-8"))
    assert len(entries) == 2


def test_vector_files_use_lf_and_gitattributes_locks_eol() -> None:
    repo_root = VECTOR_DIR.parents[2]
    gitattributes = (repo_root / ".gitattributes").read_text(encoding="utf-8")
    assert "tests/vectors/**/*.json text eol=lf" in gitattributes.splitlines()

    json_files = sorted(VECTOR_DIR.glob("*.json"))
    assert len(json_files) == 10
    for path in json_files:
        assert b"\r" not in path.read_bytes(), f"{path.name} phải dùng LF, không chứa CRLF"
