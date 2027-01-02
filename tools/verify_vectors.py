"""Sinh và kiểm tra bộ vector kiểm thử độc lập cho giao thức ZCL Teleport v1.

Chạy::

    python tools/verify_vectors.py --write   # sinh/cập nhật 10 file JSON trong tests/vectors/protocol_v1/
    python tools/verify_vectors.py --check   # kiểm tra byte-for-byte và chạy đối chiếu ngược với core/trust
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from teleport.core.bitfield import MAX_BITFIELD_BASE64_LEN, MAX_BITFIELD_BYTES, Bitfield
from teleport.core.blocks import (
    BLOCK_HEADER,
    BLOCK_SIZE,
    BLOCK_TYPE,
    MAX_BLOCKS,
    MAX_FILE_SIZE,
    STREAM_BLOCK_HEADER,
    STREAM_BLOCK_TYPE,
    SWARM_BLOCK_HEADER,
    SWARM_BLOCK_TYPE,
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
    MAX_CLIP_MESSAGE_SIZE,
    MAX_PNG_BYTES,
    MAX_TEXT_BYTES,
    PNG_FRAGMENT_BYTES,
    PNG_SIGNATURE,
    ClipAssembler,
    ClipReady,
    LoopGuard,
    image_fingerprint,
    is_sensitive,
    normalize_text,
    split_clip,
    text_fingerprint,
)
from teleport.core.delta import (
    DELTA_BATCH_SIZE,
    DELTA_SAMPLE_THRESHOLD,
    DeltaIndexEntry,
    decode_delta_index,
    delta_lookup_key,
    encode_delta_index,
    remaining_batches,
    sample_block_indices,
)
from teleport.core.discovery import (
    MAX_ADDRESSES,
    TXT_NAME_MAX_BYTES,
    DiscoveryRecordError,
    ResolvedService,
    build_txt,
    filter_addresses,
    parse_service,
    truncate_txt_name,
)
from teleport.core.discovery import (
    PROTOCOL_VERSION as DISCOVERY_PROTO,
)
from teleport.core.filenames import (
    FALLBACK_MAX_BYTES,
    FALLBACK_NAME,
    MAX_NAME_BYTES,
    MAX_PATH_DEPTH,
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
    MAX_JSON_DEPTH,
    MAX_MESSAGE_SIZE,
    MAX_PAIRING_MESSAGE_SIZE,
    FramingError,
    decode_body,
    decode_header,
    encode_message,
)
from teleport.core.merkle import MerkleStream, merkle_root
from teleport.core.messages import (
    CAP_MULTI_STREAM_V1,
    CAP_PAUSE_V1,
    CAP_STREAM_V1,
    CAP_SWARM_V1,
    PROTOCOL_VERSION,
    Accept,
    Cancel,
    ChatText,
    Clipboard,
    Complete,
    ControlOpen,
    DataOpen,
    DataStreamOpen,
    DeltaMatch,
    DeltaProbe,
    FileEntry,
    Hello,
    MessageError,
    Offer,
    OfferChunk,
    PairAbort,
    PairCommit,
    PairConfirm,
    PairNonce,
    PairRequest,
    PairReveal,
    Ping,
    Pong,
    Reject,
    Resume,
    SwarmDataOpen,
    SwarmHashes,
    SwarmHave,
    SwarmJoin,
    SwarmLeave,
    SwarmOffer,
    SwarmPull,
    SwarmPullReject,
    SwarmState,
    TransferPause,
    TransferResume,
    UnknownMessageType,
    Verified,
    WrongConnectionKind,
    check_message_kind,
    opening_kind,
    parse_message,
    to_dict,
)
from teleport.core.pairing_code import (
    CODE_DIGITS,
    NONCE_SIZE,
    PROOF_SIGNATURE_SIZE,
    check_commitment,
    format_code,
    make_commitment,
    pairing_code,
    proof_payload,
)
from teleport.core.receipts import (
    RECEIPT_SCHEMA,
    ReceiptFile,
    ReceiptPayload,
    TransferReceipt,
    canonical_payload_bytes,
    decode_receipt,
    encode_receipt,
)
from teleport.core.transfer import Direction
from teleport.trust.identity import peer_cert_from_pem, verify_pairing_proof, verify_signature

VECTOR_DIR = Path(__file__).resolve().parent.parent / "tests" / "vectors" / "protocol_v1"

# Hai chứng chỉ X.509 v3 P-256 tất định sinh từ khóa dẫn xuất cố định (khớp 100% hợp đồng trust.identity)
_DEVICE_A_ID = "54bdced00f05599a41ddf4d5feea7beb"
_DEVICE_A_FP = "559abecb121970a1573228b6f94904df26764ece74e143c11bfc62ecf2fb1f07"
_DEVICE_A_PEM = (
    "-----BEGIN CERTIFICATE-----\n"
    "MIIBZDCCAQqgAwIBAgIQQUqKS0biLwzmgdFbhU5Q2TAKBggqhkjOPQQDAjA0MTIw\n"
    "MAYDVQQDDCl0ZWxlcG9ydC01NGJkY2VkMDBmMDU1OTlhNDFkZGY0ZDVmZWVhN2Jl\n"
    "YjAeFw0yNjAxMDEwMDAwMDBaFw0zNjAxMDEwMDAwMDBaMDQxMjAwBgNVBAMMKXRl\n"
    "bGVwb3J0LTU0YmRjZWQwMGYwNTU5OWE0MWRkZjRkNWZlZWE3YmViMFkwEwYHKoZI\n"
    "zj0CAQYIKoZIzj0DAQcDQgAEDgHeVLKpXsVgpf+Gax0BP1RKIhD7IQWXxpy1rRMB\n"
    "Hsd4uGl1WApUizoRCbdMkJLQkHM8VhZgx9uXgwopjiCdTjAKBggqhkjOPQQDAgNI\n"
    "ADBFAiEApu9u82JhcNLDNmXd5SlsviA1yNZyKdHbsCj2vDfegAcCIHbH4lURgbZd\n"
    "mZg9au4yWGfQ4OisWGPPoeTk21m8+v16\n"
    "-----END CERTIFICATE-----\n"
)

_DEVICE_B_ID = "9e615753209e73a06d94e2aa60f96ede"
_DEVICE_B_FP = "703f4e4d5da79dc3bb91dd1ddec813f746520681f251cc396dae08e1381560d2"
_DEVICE_B_PEM = (
    "-----BEGIN CERTIFICATE-----\n"
    "MIIBZTCCAQqgAwIBAgIQMMcfkBkgnIkG6S8Xwt8ALDAKBggqhkjOPQQDAjA0MTIw\n"
    "MAYDVQQDDCl0ZWxlcG9ydC05ZTYxNTc1MzIwOWU3M2EwNmQ5NGUyYWE2MGY5NmVk\n"
    "ZTAeFw0yNjAxMDEwMDAwMDBaFw0zNjAxMDEwMDAwMDBaMDQxMjAwBgNVBAMMKXRl\n"
    "bGVwb3J0LTllNjE1NzUzMjA5ZTczYTA2ZDk0ZTJhYTYwZjk2ZWRlMFkwEwYHKoZI\n"
    "zj0CAQYIKoZIzj0DAQcDQgAEmlMYiXyJZ2fIZUebD4CZt83no0vrBw9RgZdi8QEH\n"
    "zv4ks2DnDKaVPt4lF1PcCZoP0Y535/VuAzkzPXpX8gLFDDAKBggqhkjOPQQDAgNJ\n"
    "ADBGAiEAw+Nw2iv8mxssFaA10vahtpRQCOMFh3709XTptyz3lK0CIQCIRvZDSdLj\n"
    "OEzD6WUJOeWY8XVwZfe6TkQZVd1rHlMDgA==\n"
    "-----END CERTIFICATE-----\n"
)

# Chữ ký ECDSA P-256 (r || s, 64 byte) cố định được ký sẵn bằng khóa riêng của A và B trên vector bên dưới
_CERT_A_PROOF_SIG_HEX = (
    "43572390934026aa5c702a74ac903d06e2094f5f84c63d7e9b60ba20d80af5aa"
    "77cddd94476f9bae0305c8b71a1db3d4ebf47e5b7b28b3942a91601e5ba7d999"
)
_CERT_B_RECEIPT_SIG_HEX = (
    "d02e8828c7e70041e0c7577e5cf1fcef16cf0129a19a4c24c075ba9593e61398"
    "200bb85b83f8541752e41dd48d29943956f8a82402ac8504a091131d198f6e86"
)

_ID_1 = _DEVICE_A_ID
_ID_2 = _DEVICE_B_ID
_ID_3 = "0123456789abcdef0123456789abcdef"
_TID_1 = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
_TID_2 = "11223344556677889900aabbccddeeff"
_HASH_ZERO = hashlib.sha256(b"").hexdigest()
_HASH_LEAF_0 = hashlib.sha256(b"\x00").hexdigest()
_MINIMAL_PNG = PNG_SIGNATURE + base64.b64decode(
    "AAAADUlIRFIAAAABAAAAAQgGAAAAHxXWhgAAAA1JREFUGFdjYGBgAAAABAABJzQnCgAAAABJRU5ErkJggg=="
)


def _nest_dict(depth: int) -> dict[str, Any]:
    obj: dict[str, Any] = {"leaf": 1}
    for _ in range(depth - 1):
        obj = {"next": obj}
    return obj


def _build_framing_vectors() -> dict[str, Any]:
    m1 = {"leaf": 1}
    m2 = {"msg_id": _ID_1, "text": "Xin chào LAN", "type": "chat_text"}
    m_depth_64 = _nest_dict(MAX_JSON_DEPTH)

    valid_cases = [
        {"name": "empty_object", "obj": {}, "wire_hex": encode_message({}).hex()},
        {"name": "utf8_chat", "obj": m2, "wire_hex": encode_message(m2).hex()},
        {
            "name": "max_depth_64",
            "obj": m_depth_64,
            "wire_hex": encode_message(m_depth_64).hex(),
        },
        {
            "name": "concatenated_two_frames",
            "objs": [m1, m2],
            "wire_hex": (encode_message(m1) + encode_message(m2)).hex(),
        },
    ]

    return {
        "schema": "teleport-vectors-framing-v1",
        "constants": {
            "MAX_MESSAGE_SIZE": MAX_MESSAGE_SIZE,
            "MAX_PAIRING_MESSAGE_SIZE": MAX_PAIRING_MESSAGE_SIZE,
            "MAX_JSON_DEPTH": MAX_JSON_DEPTH,
        },
        "valid": valid_cases,
        "invalid_headers": [
            {
                "name": "control_too_large",
                "header_hex": (MAX_MESSAGE_SIZE + 1).to_bytes(4, "big").hex(),
                "max_size": MAX_MESSAGE_SIZE,
            },
            {
                "name": "pairing_too_large",
                "header_hex": (MAX_PAIRING_MESSAGE_SIZE + 1).to_bytes(4, "big").hex(),
                "max_size": MAX_PAIRING_MESSAGE_SIZE,
            },
        ],
        "invalid_bodies": [
            {"name": "invalid_utf8", "body_hex": "fffe"},
            {"name": "utf8_bom_prefix", "body_hex": (b"\xef\xbb\xbf" + b"{}").hex()},
            {"name": "json_array", "body_hex": b"[]".hex()},
            {"name": "json_scalar", "body_hex": b"123".hex()},
            {
                "name": "depth_65_exceeded",
                "body_hex": encode_message(_nest_dict(MAX_JSON_DEPTH + 1))[4:].hex(),
            },
        ],
    }


def _build_messages_vectors() -> dict[str, Any]:
    na_hex = bytes(range(32)).hex()
    nb_hex = bytes(range(32, 64)).hex()
    commitment = make_commitment(_DEVICE_B_FP, bytes.fromhex(nb_hex))
    swarm_hashes_b64 = base64.b64encode(bytes.fromhex(_HASH_LEAF_0) + bytes.fromhex(_HASH_ZERO)).decode(
        "ascii"
    )
    png_b64 = base64.b64encode(_MINIMAL_PNG).decode("ascii")

    entries = [
        ("hello_windows", Hello(1, _ID_1, "MayBanLamViec", "1.9.0", "windows"), None, None),
        (
            "hello_android_forward_compat",
            Hello(1, _ID_2, "Pixel 9", "2.0.0", "android", (CAP_SWARM_V1,)),
            None,
            None,
        ),
        (
            "hello_full_capabilities",
            Hello(
                1,
                _ID_2,
                "Pixel 9",
                "2.3.0",
                "android",
                (CAP_SWARM_V1, CAP_PAUSE_V1, CAP_STREAM_V1, CAP_MULTI_STREAM_V1),
            ),
            None,
            None,
        ),
        ("pair_request", PairRequest(_DEVICE_A_PEM), "opening", False),
        ("pair_commit", PairCommit(commitment), "pairing", None),
        ("pair_nonce", PairNonce(na_hex, _CERT_A_PROOF_SIG_HEX), "pairing", None),
        ("pair_reveal", PairReveal(nb_hex), "pairing", None),
        ("pair_confirm", PairConfirm(), "pairing", None),
        ("pair_abort", PairAbort("user"), "pairing", None),
        ("control_open", ControlOpen(), "opening", True),
        ("ping", Ping(1_700_000_000_123), "control", None),
        ("pong", Pong(1_700_000_000_123), "control", None),
        ("data_open", DataOpen(_TID_1, 0, 1), "opening", True),
        ("data_stream_open", DataStreamOpen(_TID_1, 0, 1), "opening", True),
        ("data_stream_open_parallel", DataStreamOpen(_TID_1, 2, 3), "opening", True),
        ("swarm_data_open", SwarmDataOpen(_ID_1, _TID_2, _ID_2, 1), "opening", True),
        (
            "offer_full_features",
            Offer(
                transfer_id=_TID_1,
                block_size=BLOCK_SIZE,
                files=(
                    FileEntry("readme.txt", 12, 1_700_000_000_000),
                    FileEntry("main.py", 2048, 1_700_000_000_000, rel_path="src/main.py"),
                    FileEntry("empty_dir", 0, 1_700_000_000_000, rel_path="assets/empty_dir", is_dir=True),
                ),
                delta=True,
                swarm=SwarmOffer(_TID_2, (_ID_2, _ID_3)),
            ),
            "control",
            None,
        ),
        (
            "offer_chunk",
            OfferChunk(_TID_1, 0, (FileEntry("readme.txt", 12, 1_700_000_000_000),)),
            "control",
            None,
        ),
        ("accept", Accept(_TID_1), "control", None),
        ("reject_no_space", Reject(_TID_1, "no_space", needed=10_000, available=512), "control", None),
        (
            "reject_file_too_large",
            Reject(_TID_1, "file_too_large", file_index=0, max_size=4_294_967_295),
            "control",
            None,
        ),
        ("reject_user", Reject(_TID_1, "user"), "control", None),
        ("resume", Resume(_TID_1, 0, 1, "gA=="), "control", None),
        ("resume_multi_stream", Resume(_TID_1, 0, 2, "gA==", streams=3), "control", None),
        ("complete", Complete(_TID_1, 0, _HASH_LEAF_0), "control", None),
        ("verified", Verified(_TID_1, 0), "control", None),
        ("cancel", Cancel(_TID_1, "user"), "control", None),
        ("delta_probe", DeltaProbe(_TID_1, 1, 1, ((0, _HASH_LEAF_0), (2, _HASH_ZERO))), "control", None),
        ("delta_match", DeltaMatch(_TID_1, 1, 1, (0,)), "control", None),
        ("swarm_join", SwarmJoin(_ID_1, _TID_2, _TID_1), "control", None),
        ("swarm_leave", SwarmLeave(_ID_1, _TID_2, "done"), "control", None),
        ("swarm_hashes", SwarmHashes(_TID_2, _TID_1, 0, 0, swarm_hashes_b64), "control", None),
        ("swarm_state", SwarmState(_ID_1, _TID_2, 0, 2, (4, 7)), "control", None),
        ("swarm_have", SwarmHave(_ID_1, _TID_2, 0, (2, 3)), "control", None),
        ("swarm_pull", SwarmPull(_ID_1, _TID_2, 0, 1, (2, 3), urgent=True), "control", None),
        ("swarm_pull_reject", SwarmPullReject(_ID_1, _TID_2, 0, 1, (3,), "busy"), "control", None),
        (
            "clipboard_text",
            Clipboard(_ID_3, "text", text_fingerprint("Xin chào\n"), 12, 0, 1, "Xin chào\n"),
            "control",
            None,
        ),
        (
            "clipboard_png",
            Clipboard(
                _ID_3, "image/png", hashlib.sha256(_MINIMAL_PNG).hexdigest(), len(_MINIMAL_PNG), 0, 1, png_b64
            ),
            "control",
            None,
        ),
        ("chat_text", ChatText(_ID_3, "Đã nhận đủ tệp."), "control", None),
        ("transfer_pause", TransferPause(_TID_1), "control", None),
        ("transfer_resume", TransferResume(_TID_1), "control", None),
    ]

    valid: list[dict[str, Any]] = []
    for case_name, msg, kind, has_cert in entries:
        d = to_dict(msg)
        item: dict[str, Any] = {
            "name": case_name,
            "type": msg.TYPE,
            "dict": d,
            "wire_hex": encode_message(d).hex(),
        }
        if kind is not None:
            item["connection_kind"] = kind
        if has_cert is not None:
            item["has_client_cert"] = has_cert
        valid.append(item)

    return {
        "schema": "teleport-vectors-messages-v1",
        "protocol_version": PROTOCOL_VERSION,
        "valid": valid,
        "invalid": [
            {"name": "unknown_type", "error": "UnknownMessageType", "dict": {"type": "future_v99_msg"}},
            {"name": "missing_type", "error": "MessageError", "dict": {"protocol": 1}},
            {
                "name": "hello_bool_protocol",
                "error": "MessageError",
                "dict": {
                    "type": "hello",
                    "protocol": True,
                    "device_id": _ID_1,
                    "name": "PC",
                    "app_version": "1.9.0",
                    "os": "linux",
                },
            },
            {
                "name": "offer_wrong_block_size",
                "error": "MessageError",
                "dict": {
                    "type": "offer",
                    "transfer_id": _TID_1,
                    "block_size": 512,
                    "files": [{"name": "a.txt", "size": 1, "mtime": 0}],
                },
            },
            {
                "name": "reject_no_space_missing_needed",
                "error": "MessageError",
                "dict": {"type": "reject", "transfer_id": _TID_1, "reason": "no_space", "available": 10},
            },
            {
                "name": "file_entry_rel_path_traversal",
                "error": "MessageError",
                "dict": {
                    "type": "offer",
                    "transfer_id": _TID_1,
                    "block_size": BLOCK_SIZE,
                    "files": [{"name": "a.txt", "size": 1, "mtime": 0, "rel_path": "../a.txt"}],
                },
            },
            {
                "name": "delta_probe_unsorted_indices",
                "error": "MessageError",
                "dict": {
                    "type": "delta_probe",
                    "transfer_id": _TID_1,
                    "file_index": 0,
                    "seq": 1,
                    "hashes": [[2, _HASH_ZERO], [1, _HASH_LEAF_0]],
                },
            },
            {
                "name": "clipboard_png_bad_base64",
                "error": "MessageError",
                "dict": {
                    "type": "clipboard",
                    "clip_id": _ID_1,
                    "kind": "image/png",
                    "sha256": _HASH_ZERO,
                    "total": 4,
                    "index": 0,
                    "count": 1,
                    "data": "AB==",
                },
            },
            {
                "name": "data_stream_open_stream_id_too_large",
                "error": "MessageError",
                "dict": {"type": "data_stream_open", "transfer_id": _TID_1, "stream_id": 4, "seq": 1},
            },
            {
                "name": "data_stream_open_stream_id_negative",
                "error": "MessageError",
                "dict": {"type": "data_stream_open", "transfer_id": _TID_1, "stream_id": -1, "seq": 1},
            },
            {
                "name": "resume_streams_zero",
                "error": "MessageError",
                "dict": {
                    "type": "resume",
                    "transfer_id": _TID_1,
                    "file_index": 0,
                    "seq": 1,
                    "bitfield": "gA==",
                    "streams": 0,
                },
            },
            {
                "name": "resume_streams_too_large",
                "error": "MessageError",
                "dict": {
                    "type": "resume",
                    "transfer_id": _TID_1,
                    "file_index": 0,
                    "seq": 1,
                    "bitfield": "gA==",
                    "streams": 5,
                },
            },
        ],
        "wrong_connection_kind": [
            {"name": "offer_on_pairing", "connection_kind": "pairing", "dict": to_dict(Accept(_TID_1))},
            {
                "name": "pair_commit_on_control",
                "connection_kind": "control",
                "dict": to_dict(PairCommit(commitment)),
            },
            {
                "name": "pair_request_with_cert",
                "has_client_cert": True,
                "dict": to_dict(PairRequest(_DEVICE_A_PEM)),
            },
            {"name": "control_open_without_cert", "has_client_cert": False, "dict": to_dict(ControlOpen())},
        ],
    }


def _build_blocks_vectors() -> dict[str, Any]:
    sample_payload = b"hello block"
    sample_sha = hashlib.sha256(sample_payload).digest()
    full_sha = hashlib.sha256(b"\xaa" * 32).digest()

    metrics_inputs = [
        (0, None),
        (1, 0),
        (BLOCK_SIZE - 1, 0),
        (BLOCK_SIZE, 0),
        (BLOCK_SIZE + 1, 0),
        (BLOCK_SIZE + 1, 1),
        (MAX_FILE_SIZE, MAX_BLOCKS - 1),
    ]
    metrics = []
    for size, idx in metrics_inputs:
        entry: dict[str, Any] = {"size": size, "block_count": block_count(size)}
        if idx is not None:
            entry["index"] = idx
            entry["block_length"] = block_length(size, idx)
        metrics.append(entry)

    return {
        "schema": "teleport-vectors-blocks-v1",
        "constants": {
            "BLOCK_SIZE": BLOCK_SIZE,
            "BLOCK_TYPE": BLOCK_TYPE,
            "SWARM_BLOCK_TYPE": SWARM_BLOCK_TYPE,
            "STREAM_BLOCK_TYPE": STREAM_BLOCK_TYPE,
            "BLOCK_HEADER_SIZE": BLOCK_HEADER.size,
            "SWARM_BLOCK_HEADER_SIZE": SWARM_BLOCK_HEADER.size,
            "STREAM_BLOCK_HEADER_SIZE": STREAM_BLOCK_HEADER.size,
            "MAX_FILE_SIZE": MAX_FILE_SIZE,
            "MAX_BLOCKS": MAX_BLOCKS,
        },
        "metrics": metrics,
        "valid_headers": [
            {
                "name": "single_small_block",
                "index": 0,
                "length": len(sample_payload),
                "sha256_hex": sample_sha.hex(),
                "file_size": len(sample_payload),
                "header_hex": pack_header(0, len(sample_payload), sample_sha).hex(),
            },
            {
                "name": "second_full_block",
                "index": 1,
                "length": BLOCK_SIZE,
                "sha256_hex": full_sha.hex(),
                "file_size": 2 * BLOCK_SIZE,
                "header_hex": pack_header(1, BLOCK_SIZE, full_sha).hex(),
            },
        ],
        "valid_swarm_headers": [
            {
                "name": "swarm_file_1_block_0",
                "file_index": 1,
                "index": 0,
                "length": len(sample_payload),
                "sha256_hex": sample_sha.hex(),
                "file_sizes": [BLOCK_SIZE, len(sample_payload)],
                "header_hex": pack_swarm_header(1, 0, len(sample_payload), sample_sha).hex(),
            }
        ],
        "valid_stream_headers": [
            {
                "name": "stream_file_1_block_0",
                "file_index": 1,
                "index": 0,
                "length": len(sample_payload),
                "sha256_hex": sample_sha.hex(),
                "file_sizes": [BLOCK_SIZE, len(sample_payload)],
                "header_hex": pack_stream_header(1, 0, len(sample_payload), sample_sha).hex(),
            },
            {
                "name": "stream_file_0_full_block",
                "file_index": 0,
                "index": 1,
                "length": BLOCK_SIZE,
                "sha256_hex": full_sha.hex(),
                "file_sizes": [2 * BLOCK_SIZE, len(sample_payload)],
                "header_hex": pack_stream_header(0, 1, BLOCK_SIZE, full_sha).hex(),
            },
        ],
        "invalid_stream_headers": [
            {"name": "too_short", "header_hex": "04" + "00" * 43},
            {
                "name": "wrong_type_swarm",
                "header_hex": pack_swarm_header(0, 0, len(sample_payload), sample_sha).hex(),
            },
            {
                "name": "zero_length",
                "header_hex": STREAM_BLOCK_HEADER.pack(STREAM_BLOCK_TYPE, 0, 0, 0, sample_sha).hex(),
            },
            {
                "name": "length_exceeds_block_size",
                "header_hex": STREAM_BLOCK_HEADER.pack(
                    STREAM_BLOCK_TYPE, 0, 0, BLOCK_SIZE + 1, sample_sha
                ).hex(),
            },
        ],
        "check_stream_block_errors": [
            {
                "name": "file_index_out_of_range",
                "header_hex": pack_stream_header(2, 0, len(sample_payload), sample_sha).hex(),
                "file_sizes": [BLOCK_SIZE, len(sample_payload)],
            },
            {
                "name": "length_mismatch_for_tail",
                "header_hex": pack_stream_header(1, 0, 12, sample_sha).hex(),
                "file_sizes": [BLOCK_SIZE, len(sample_payload)],
            },
        ],
        "invalid_headers": [
            {"name": "too_short", "header_hex": "02" + "00" * 39},
            {"name": "wrong_type", "header_hex": "01" + pack_header(0, 1, sample_sha)[1:].hex()},
            {
                "name": "zero_length",
                "header_hex": BLOCK_HEADER.pack(BLOCK_TYPE, 0, 0, sample_sha).hex(),
            },
            {
                "name": "length_exceeds_block_size",
                "header_hex": BLOCK_HEADER.pack(BLOCK_TYPE, 0, BLOCK_SIZE + 1, sample_sha).hex(),
            },
        ],
        "check_block_errors": [
            {
                "name": "index_out_of_range",
                "header_hex": pack_header(1, len(sample_payload), sample_sha).hex(),
                "file_size": len(sample_payload),
            },
            {
                "name": "length_mismatch_for_tail",
                "header_hex": pack_header(0, 12, sample_sha).hex(),
                "file_size": len(sample_payload),
            },
        ],
    }


def _build_merkle_vectors() -> dict[str, Any]:
    cases = []
    for n in (0, 1, 2, 3, 4, 5, 7, 8):
        leaves = [hashlib.sha256(bytes([i])).digest() for i in range(n)]
        stream = MerkleStream()
        for leaf in leaves:
            stream.feed(leaf)
        root_hex = merkle_root(b"".join(leaves)).hex()
        assert stream.root().hex() == root_hex
        cases.append(
            {
                "leaf_count": n,
                "leaves_hex": [leaf.hex() for leaf in leaves],
                "root_hex": root_hex,
            }
        )
    return {
        "schema": "teleport-vectors-merkle-v1",
        "empty_root_hex": _HASH_ZERO,
        "cases": cases,
    }


def _build_bitfield_vectors() -> dict[str, Any]:
    specs = [
        ("empty_0", 0, []),
        ("single_set_1", 1, [0]),
        ("single_clear_1", 1, []),
        ("msb_order_8", 8, [0, 7]),
        ("ten_blocks_sparse", 10, [0, 7, 9]),
        ("sixteen_all_set", 16, list(range(16))),
    ]
    valid = []
    for name, n, bits in specs:
        bf = Bitfield(n)
        for b in bits:
            bf.set(b)
        valid.append(
            {
                "name": name,
                "n": n,
                "set_bits": bits,
                "bytes_hex": bf.to_bytes().hex(),
                "base64": bf.to_base64(),
                "all_set": bf.all_set(),
                "missing": list(bf.missing()),
            }
        )
    return {
        "schema": "teleport-vectors-bitfield-v1",
        "constants": {
            "MAX_BITFIELD_BYTES": MAX_BITFIELD_BYTES,
            "MAX_BITFIELD_BASE64_LEN": MAX_BITFIELD_BASE64_LEN,
        },
        "valid": valid,
        "invalid": [
            {"name": "nonzero_padding_bits", "n": 1, "base64": "QA=="},
            {"name": "non_canonical_base64", "n": 1, "base64": "AB=="},
            {"name": "wrong_length", "n": 8, "base64": "gAA="},
            {"name": "whitespace_in_base64", "n": 8, "base64": "gA==\n"},
            {"name": "non_ascii", "n": 8, "base64": "gA=á"},
        ],
    }


def _build_pairing_vectors() -> dict[str, Any]:
    fp_a = hashlib.sha256(b"teleport test vector A").hexdigest()
    fp_b = hashlib.sha256(b"teleport test vector B").hexdigest()
    n_a = bytes(range(32))
    n_b = bytes(range(32, 64))
    commitment = make_commitment(fp_b, n_b)
    payload = proof_payload(fp_a, fp_b, n_a, commitment)

    cert_a_commitment = make_commitment(_DEVICE_B_FP, n_b)
    cert_a_payload = proof_payload(_DEVICE_A_FP, _DEVICE_B_FP, n_a, cert_a_commitment)

    return {
        "schema": "teleport-vectors-pairing-v1",
        "constants": {
            "NONCE_SIZE": NONCE_SIZE,
            "CODE_DIGITS": CODE_DIGITS,
            "PROOF_SIGNATURE_SIZE": PROOF_SIGNATURE_SIZE,
        },
        "protocol_doc_vector": {
            "fp_initiator": fp_a,
            "fp_responder": fp_b,
            "nonce_initiator_hex": n_a.hex(),
            "nonce_responder_hex": n_b.hex(),
            "commitment_hex": commitment,
            "code": pairing_code(fp_a, fp_b, n_a, n_b),
            "formatted_code": format_code(pairing_code(fp_a, fp_b, n_a, n_b)),
            "swapped_roles_code": pairing_code(fp_b, fp_a, n_a, n_b),
            "swapped_nonces_code": pairing_code(fp_a, fp_b, n_b, n_a),
            "proof_payload_hex": payload.hex(),
            "standalone_test_pubkey_uncompressed_hex": (
                "0439390e2245eec503026763deedb561da31191fc173c7f0cebcc2b1f75c9da0"
                "44ca2716a45d26999d21f0bc87a313402e594bd79eafbbd911aa29fd6cb27dc287"
            ),
            "standalone_test_signature_hex": (
                "a64c0dcb5ec6ee7dc8acc45acbc3d240684b8e8136f20b87213ed20fdcae2724"
                "436c0d36d1bbb51bc79fb260ffcd9096f8066a16ccd506c3a934fcc2129bfa6e"
            ),
        },
        "x509_pairing_proof": {
            "initiator_device_id": _DEVICE_A_ID,
            "initiator_fingerprint": _DEVICE_A_FP,
            "initiator_cert_pem": _DEVICE_A_PEM,
            "responder_device_id": _DEVICE_B_ID,
            "responder_fingerprint": _DEVICE_B_FP,
            "responder_cert_pem": _DEVICE_B_PEM,
            "nonce_initiator_hex": n_a.hex(),
            "nonce_responder_hex": n_b.hex(),
            "commitment_hex": cert_a_commitment,
            "proof_payload_hex": cert_a_payload.hex(),
            "signature_hex": _CERT_A_PROOF_SIG_HEX,
            "code": pairing_code(_DEVICE_A_FP, _DEVICE_B_FP, n_a, n_b),
        },
    }


def _build_discovery_vectors() -> dict[str, Any]:
    long_vn = "Máy-Tính-" + "ễ" * 64  # > 200 byte UTF-8 khi kết hợp nhiều ký tự 3 byte
    # Đảm bảo <= 64 code point theo MAX_NAME_LEN của validate_device_name
    long_vn = ("Máy-" + "ễ" * 58)[:64]
    zwj_tail = ("ThiếtBị" + "\u200d" + " " + "😀" * 50)[:64]

    normal_txt = build_txt(_ID_1, "MayBanLamViec", "linux")
    stealth_txt = build_txt(_ID_1, "MayBanLamViec", "macos", stealth=True)

    return {
        "schema": "teleport-vectors-discovery-v1",
        "constants": {
            "TXT_NAME_MAX_BYTES": TXT_NAME_MAX_BYTES,
            "MAX_ADDRESSES": MAX_ADDRESSES,
            "PROTOCOL_VERSION": DISCOVERY_PROTO,
        },
        "truncate_txt_name": [
            {"input": "Laptop-Cua-Tung", "expected": truncate_txt_name("Laptop-Cua-Tung")},
            {"input": long_vn, "expected": truncate_txt_name(long_vn)},
            {"input": zwj_tail, "expected": truncate_txt_name(zwj_tail)},
        ],
        "build_txt": [
            {"device_id": _ID_1, "name": "MayBanLamViec", "os": "linux", "stealth": False, "txt": normal_txt},
            {"device_id": _ID_1, "name": "MayBanLamViec", "os": "macos", "stealth": True, "txt": stealth_txt},
        ],
        "filter_addresses": [
            {
                "name": "lan_only_filters_non_lan",
                "lan_only": True,
                "input": [
                    "127.0.0.1",
                    "169.254.10.20",
                    "8.8.8.8",
                    "224.0.0.251",
                    "0.0.0.5",
                    "192.168.1.50",
                    "10.0.0.2",
                    "192.168.1.50",
                    "172.16.0.9",
                ],
                "expected": list(
                    filter_addresses(
                        [
                            "127.0.0.1",
                            "169.254.10.20",
                            "8.8.8.8",
                            "224.0.0.251",
                            "0.0.0.5",
                            "192.168.1.50",
                            "10.0.0.2",
                            "192.168.1.50",
                            "172.16.0.9",
                        ],
                        lan_only=True,
                    )
                ),
            }
        ],
        "parse_service_valid": [
            {
                "name": "valid_service",
                "service_name": f"{_ID_1}._teleport._tcp.local.",
                "txt": {k: v for k, v in normal_txt.items()},
                "port": 45678,
                "addresses": ["192.168.1.10", "8.8.4.4"],
                "expected": {
                    "device_id": _ID_1,
                    "name": normal_txt["name"],
                    "os": normal_txt["os"],
                    "proto": DISCOVERY_PROTO,
                    "port": 45678,
                    "addresses": ["192.168.1.10"],
                },
            }
        ],
        "parse_service_invalid": [
            {
                "name": "uppercase_ID_key",
                "service_name": f"{_ID_1}._teleport._tcp.local.",
                "txt": {"ID": _ID_1, "name": "PC", "os": "linux", "proto": "1"},
                "port": 45678,
                "addresses": ["192.168.1.10"],
            },
            {
                "name": "missing_value_none",
                "service_name": f"{_ID_1}._teleport._tcp.local.",
                "txt": {"id": _ID_1, "name": None, "os": "linux", "proto": "1"},
                "port": 45678,
                "addresses": ["192.168.1.10"],
            },
            {
                "name": "mismatched_id_vs_instance",
                "service_name": f"{_ID_1}._teleport._tcp.local.",
                "txt": {"id": _ID_2, "name": "PC", "os": "linux", "proto": "1"},
                "port": 45678,
                "addresses": ["192.168.1.10"],
            },
            {
                "name": "leading_zero_proto",
                "service_name": f"{_ID_1}._teleport._tcp.local.",
                "txt": {"id": _ID_1, "name": "PC", "os": "linux", "proto": "01"},
                "port": 45678,
                "addresses": ["192.168.1.10"],
            },
            {
                "name": "only_public_and_loopback_ips",
                "service_name": f"{_ID_1}._teleport._tcp.local.",
                "txt": {"id": _ID_1, "name": "PC", "os": "linux", "proto": "1"},
                "port": 45678,
                "addresses": ["127.0.0.1", "8.8.8.8"],
            },
        ],
    }


def _build_filenames_vectors() -> dict[str, Any]:
    long_base = "a" * 260 + ".txt"
    raw_names = [
        "report.pdf",
        "../../evil.txt",
        r"C:\Windows\System32\drivers.sys",
        r"\\?\C:\secret.txt",
        'a<b>c:d"e|f?g*h.txt',
        "trailing. . ",
        "CON",
        "NUL.txt",
        "COM\u00b9",
        ".teleport",
        "anh\u202egpj.exe",
        "Tie\u0302\u0301ng Vie\u0323\u0302t.txt",
        "a/b/",
        long_base,
    ]
    sanitize_cases = [{"input": s, "expected": sanitize_filename(s)} for s in raw_names]

    rel_inputs = [
        "docs/readme.md",
        r"a\b\c.txt",
        "../../x/./y/file.bin",
        "CON/nested/file.txt",
        "a/b/c/d/e",
    ]
    rel_cases = [
        {
            "input": s,
            "max_depth": 4 if s == "a/b/c/d/e" else MAX_PATH_DEPTH,
            "expected": sanitize_rel_path(s, max_depth=4 if s == "a/b/c/d/e" else MAX_PATH_DEPTH),
        }
        for s in rel_inputs
    ]

    dedupe_single = ["BaoCao.pdf", "baocao.pdf", "BaoCao (1).pdf"]
    dedupe_paths = ["docs/Note.md", "docs/note.md", "note.md", "Note.md"]

    return {
        "schema": "teleport-vectors-filenames-v1",
        "constants": {
            "MAX_NAME_BYTES": MAX_NAME_BYTES,
            "MAX_PATH_DEPTH": MAX_PATH_DEPTH,
            "FALLBACK_NAME": FALLBACK_NAME,
            "FALLBACK_MAX_BYTES": FALLBACK_MAX_BYTES,
        },
        "sanitize_filename": sanitize_cases,
        "sanitize_rel_path": rel_cases,
        "is_device_name": [
            {"input": "CON", "expected": is_device_name("CON")},
            {"input": "con .txt", "expected": is_device_name("con .txt")},
            {"input": "COM\u00b9", "expected": is_device_name("COM\u00b9")},
            {"input": ".teleport", "expected": is_device_name(".teleport")},
            {"input": "console.txt", "expected": is_device_name("console.txt")},
        ],
        "fit_and_fallback": [
            {"input": long_base, "max_bytes": 64, "fit": fit_filename(long_base, 64)},
            {
                "input": "Tài liệu rất dài với tên tiếng Việt.tar.gz",
                "fallback": fallback_filename("Tài liệu rất dài với tên tiếng Việt.tar.gz"),
            },
        ],
        "dedupe_offer_names": {"input": dedupe_single, "expected": dedupe_offer_names(dedupe_single)},
        "dedupe_offer_paths": {"input": dedupe_paths, "expected": dedupe_offer_paths(dedupe_paths)},
        "prepare_outgoing_valid": [
            {"name": "hello.txt", "expected": prepare_outgoing_name("hello.txt")},
            {"rel_path": r"dir\sub\a.txt", "expected": prepare_outgoing_rel_path(r"dir\sub\a.txt")},
        ],
        "prepare_outgoing_invalid": [
            {"kind": "name", "input": ""},
            {"kind": "name", "input": "bad\nname.txt"},
            {"kind": "rel_path", "input": "dir/../secret.txt"},
        ],
    }


def _build_clipboard_vectors() -> dict[str, Any]:
    norm_cases = [
        {
            "name": "crlf_to_lf",
            "input_codepoints": [ord(c) for c in "a\r\nb\r\n"],
            "expected": normalize_text("a\r\nb\r\n"),
        },
        {
            "name": "lone_cr_preserved",
            "input_codepoints": [ord(c) for c in "a\rb"],
            "expected": normalize_text("a\rb"),
        },
        {
            "name": "non_idempotent_r_r_n",
            "input_codepoints": [ord(c) for c in "a\r\r\nb"],
            "expected": normalize_text("a\r\r\nb"),
        },
        # Surrogate cặp (\ud83d\ude00 -> 😀) và surrogate lẻ (\ud800) dùng codepoint để JSON UTF-8 hợp lệ
        {
            "name": "surrogate_pair_and_lone",
            "input_codepoints": [0x41, 0xD83D, 0xDE00, 0xD800, 0x42],
            "expected": normalize_text("A\ud83d\ude00\ud800B"),
        },
    ]

    pixels_2x2 = bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 255])
    text_sample = "Dòng 1\r\nDòng 2"
    split_text_msgs = split_clip(_ID_3, "text", text_sample)
    split_png_msgs = split_clip(_ID_1, "image/png", _MINIMAL_PNG)

    return {
        "schema": "teleport-vectors-clipboard-v1",
        "constants": {
            "MAX_TEXT_BYTES": MAX_TEXT_BYTES,
            "MAX_PNG_BYTES": MAX_PNG_BYTES,
            "MAX_CLIP_MESSAGE_SIZE": MAX_CLIP_MESSAGE_SIZE,
            "PNG_FRAGMENT_BYTES": PNG_FRAGMENT_BYTES,
        },
        "normalize_text": norm_cases,
        "text_fingerprints": [
            {"text": "Xin chào\nThế giới", "sha256": text_fingerprint("Xin chào\nThế giới")},
            {"text": "Xin chào\r\nThế giới", "sha256": text_fingerprint("Xin chào\r\nThế giới")},
        ],
        "image_fingerprint": {
            "width": 2,
            "height": 2,
            "pixel_format": "RGBA8888",
            "pixels_hex": pixels_2x2.hex(),
            "sha256": image_fingerprint(2, 2, "RGBA8888", pixels_2x2),
        },
        "is_sensitive": [
            {
                "name": "windows_history_zero",
                "formats": ["text/plain", "CanIncludeInClipboardHistory"],
                "dword_values_hex": {"CanIncludeInClipboardHistory": "00000000"},
                "expected": True,
            },
            {
                "name": "windows_history_one",
                "formats": ["text/plain", "CanIncludeInClipboardHistory"],
                "dword_values_hex": {"CanIncludeInClipboardHistory": "01000000"},
                "expected": False,
            },
            {
                "name": "qt_wrapped_windows_zero",
                "formats": ['application/x-qt-windows-mime;value="CanUploadToCloudClipboard"'],
                "dword_values_hex": {
                    'application/x-qt-windows-mime;value="CanUploadToCloudClipboard"': "00000000"
                },
                "expected": True,
            },
            {
                "name": "macos_concealed",
                "formats": ["public.utf8-plain-text", "org.nspasteboard.ConcealedType"],
                "dword_values_hex": {},
                "expected": True,
            },
            {
                "name": "kde_wayland_hint",
                "formats": ["text/plain;charset=utf-8", "x-kde-passwordManagerHint"],
                "dword_values_hex": {},
                "expected": True,
            },
        ],
        "split_clip": [
            {
                "name": "text_crlf_normalized",
                "clip_id": _ID_3,
                "kind": "text",
                "text": text_sample,
                "chunks": [to_dict(m) for m in split_text_msgs],
            },
            {
                "name": "png_minimal",
                "clip_id": _ID_1,
                "kind": "image/png",
                "png_base64": base64.b64encode(_MINIMAL_PNG).decode("ascii"),
                "chunks": [to_dict(m) for m in split_png_msgs],
            },
        ],
    }


def _build_receipts_vectors() -> dict[str, Any]:
    payload = ReceiptPayload(
        schema=RECEIPT_SCHEMA,
        transfer_id=_TID_1,
        direction=Direction.RECEIVE,
        completed_at=datetime.datetime(2026, 12, 1, 10, 30, 0, tzinfo=datetime.UTC),
        signer_device_id=_DEVICE_B_ID,
        signer_fingerprint=_DEVICE_B_FP,
        peer_device_id=_DEVICE_A_ID,
        peer_name="VectorPeerA",
        total_bytes=12,
        files=(
            ReceiptFile(
                name="docs/hello.txt",
                size=12,
                merkle_root="6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
            ),
        ),
    )
    receipt = TransferReceipt(
        payload=payload,
        signer_cert_pem=_DEVICE_B_PEM,
        signature_hex=_CERT_B_RECEIPT_SIG_HEX,
    )
    entries = [
        DeltaIndexEntry(
            key="docs/hello.txt",
            path="C:/Users/Test/Downloads/docs/hello.txt",
            size=12,
            mtime_ns=1_700_000_000_000_000_000,
            merkle_root="6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
        ),
        DeltaIndexEntry(
            key="archive.zip",
            path="C:/Users/Test/Downloads/archive.zip",
            size=2_097_152,
            mtime_ns=1_700_000_005_000_000_000,
        ),
    ]
    return {
        "schema": "teleport-vectors-receipts-delta-v1",
        "receipt": {
            "canonical_payload_hex": canonical_payload_bytes(payload).hex(),
            "encoded_json_utf8": encode_receipt(receipt).decode("utf-8"),
        },
        "delta": {
            "constants": {
                "DELTA_SAMPLE_THRESHOLD": DELTA_SAMPLE_THRESHOLD,
                "DELTA_BATCH_SIZE": DELTA_BATCH_SIZE,
            },
            "sample_block_indices": [
                {"total_blocks": 0, "expected": list(sample_block_indices(0))},
                {"total_blocks": 3, "expected": list(sample_block_indices(3))},
                {"total_blocks": 10, "expected": list(sample_block_indices(10))},
                {"total_blocks": 100, "expected": list(sample_block_indices(100))},
            ],
            "remaining_batches": [
                {
                    "total_blocks": 10,
                    "probed": [0, 3, 6, 9],
                    "batch_size": 2,
                    "expected": [list(b) for b in remaining_batches(10, [0, 3, 6, 9], batch_size=2)],
                }
            ],
            "delta_lookup_key": [
                {
                    "name": "file.txt",
                    "rel_path": r"a\.\b\file.txt",
                    "expected": delta_lookup_key("file.txt", r"a\.\b\file.txt"),
                },
                {"name": "root.bin", "rel_path": "", "expected": delta_lookup_key("root.bin", "")},
            ],
            "delta_index_json_utf8": encode_delta_index(entries).decode("utf-8"),
        },
    }


BUILDERS: dict[str, Any] = {
    "framing.json": _build_framing_vectors,
    "messages.json": _build_messages_vectors,
    "blocks.json": _build_blocks_vectors,
    "merkle.json": _build_merkle_vectors,
    "bitfield.json": _build_bitfield_vectors,
    "pairing_code.json": _build_pairing_vectors,
    "discovery_txt.json": _build_discovery_vectors,
    "filenames.json": _build_filenames_vectors,
    "clipboard_fp.json": _build_clipboard_vectors,
    "receipts.json": _build_receipts_vectors,
}


def verify_all_in_memory(vectors: dict[str, dict[str, Any]]) -> None:
    """Chạy tự kiểm tra logic trên toàn bộ vector vừa dựng (cả core lẫn trust)."""
    # Framing
    fv = vectors["framing.json"]
    for case in fv["valid"]:
        raw = bytes.fromhex(case["wire_hex"])
        if "objs" in case:
            pos = 0
            decoded = []
            while pos < len(raw):
                ln = decode_header(raw[pos : pos + 4])
                decoded.append(decode_body(raw[pos + 4 : pos + 4 + ln]))
                pos += 4 + ln
            assert decoded == case["objs"]
        else:
            ln = decode_header(raw[:4])
            assert decode_body(raw[4 : 4 + ln]) == case["obj"]
    for bad in fv["invalid_headers"]:
        try:
            decode_header(bytes.fromhex(bad["header_hex"]), max_size=bad["max_size"])
        except FramingError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng FramingError cho header {bad['name']}")
    for bad in fv["invalid_bodies"]:
        try:
            decode_body(bytes.fromhex(bad["body_hex"]))
        except FramingError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng FramingError cho body {bad['name']}")

    # Messages
    mv = vectors["messages.json"]
    for case in mv["valid"]:
        msg = parse_message(case["dict"])
        assert encode_message(to_dict(msg)).hex() == case["wire_hex"]
        kind = case.get("connection_kind")
        if kind == "opening":
            opening_kind(msg, has_client_cert=case["has_client_cert"])
        elif kind is not None:
            check_message_kind(kind, msg)
    for bad in mv["invalid"]:
        exc_type = {"UnknownMessageType": UnknownMessageType, "MessageError": MessageError}[bad["error"]]
        try:
            parse_message(bad["dict"])
        except exc_type:
            pass
        else:
            raise AssertionError(f"Kỳ vọng {bad['error']} cho {bad['name']}")
    for wk in mv["wrong_connection_kind"]:
        msg = parse_message(wk["dict"])
        try:
            if "has_client_cert" in wk:
                opening_kind(msg, has_client_cert=wk["has_client_cert"])
            else:
                check_message_kind(wk["connection_kind"], msg)
        except WrongConnectionKind:
            pass
        else:
            raise AssertionError(f"Kỳ vọng WrongConnectionKind cho {wk['name']}")

    # Blocks
    bv = vectors["blocks.json"]
    for h in bv["valid_headers"]:
        hdr = parse_header(bytes.fromhex(h["header_hex"]))
        check_block(hdr, h["file_size"])
    for h in bv["valid_swarm_headers"]:
        shdr = parse_swarm_header(bytes.fromhex(h["header_hex"]))
        check_swarm_block(shdr, h["file_sizes"])
    for h in bv["valid_stream_headers"]:
        sthdr = parse_stream_header(bytes.fromhex(h["header_hex"]))
        check_stream_block(sthdr, h["file_sizes"])
    for bad in bv["invalid_stream_headers"]:
        try:
            parse_stream_header(bytes.fromhex(bad["header_hex"]))
        except BlockError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng BlockError cho stream header {bad['name']}")
    for bad in bv["check_stream_block_errors"]:
        sthdr = parse_stream_header(bytes.fromhex(bad["header_hex"]))
        try:
            check_stream_block(sthdr, bad["file_sizes"])
        except BlockError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng BlockError cho stream check {bad['name']}")
    for bad in bv["invalid_headers"]:
        try:
            parse_header(bytes.fromhex(bad["header_hex"]))
        except BlockError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng BlockError cho {bad['name']}")

    # Bitfield
    bfv = vectors["bitfield.json"]
    for c in bfv["valid"]:
        bf = Bitfield.from_base64(c["base64"], c["n"])
        assert bf.to_bytes().hex() == c["bytes_hex"]
    for bad in bfv["invalid"]:
        try:
            Bitfield.from_base64(bad["base64"], bad["n"])
        except ValueError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng ValueError cho bitfield {bad['name']}")

    # Pairing & trust crypto
    pv = vectors["pairing_code.json"]["x509_pairing_proof"]
    peer_a = peer_cert_from_pem(pv["initiator_cert_pem"])
    assert peer_a.device_id == pv["initiator_device_id"]
    assert peer_a.fingerprint == pv["initiator_fingerprint"]
    assert check_commitment(
        pv["responder_fingerprint"], bytes.fromhex(pv["nonce_responder_hex"]), pv["commitment_hex"]
    )
    assert verify_pairing_proof(
        peer_a, bytes.fromhex(pv["proof_payload_hex"]), bytes.fromhex(pv["signature_hex"])
    )

    # Discovery
    dv = vectors["discovery_txt.json"]
    for svc in dv["parse_service_valid"]:
        raw_txt = {k.encode("ascii"): v.encode("utf-8") for k, v in svc["txt"].items()}
        parsed = parse_service(
            ResolvedService(svc["service_name"], raw_txt, svc["port"], tuple(svc["addresses"]))
        )
        assert parsed.device_id == svc["expected"]["device_id"]
        assert parsed.addresses == tuple(svc["expected"]["addresses"])
    for svc in dv["parse_service_invalid"]:
        raw_txt = {
            k.encode("ascii"): (None if v is None else v.encode("utf-8")) for k, v in svc["txt"].items()
        }
        try:
            parse_service(ResolvedService(svc["service_name"], raw_txt, svc["port"], tuple(svc["addresses"])))
        except DiscoveryRecordError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng DiscoveryRecordError cho {svc['name']}")

    # Filenames
    fnv = vectors["filenames.json"]
    for bad in fnv["prepare_outgoing_invalid"]:
        try:
            if bad["kind"] == "name":
                prepare_outgoing_name(bad["input"])
            else:
                prepare_outgoing_rel_path(bad["input"])
        except OutgoingNameError:
            pass
        else:
            raise AssertionError(f"Kỳ vọng OutgoingNameError cho {bad['input']!r}")

    # Clipboard
    cv = vectors["clipboard_fp.json"]
    for item in cv["is_sensitive"]:
        dwords = {k: bytes.fromhex(v) for k, v in item["dword_values_hex"].items()}
        assert is_sensitive(item["formats"], dwords.get) is item["expected"]
    for sc in cv["split_clip"]:
        asm = ClipAssembler()
        events = [ev for chunk in sc["chunks"] for ev in asm.feed(_ID_1, parse_message(chunk), 1.0)]
        assert len(events) == 1 and isinstance(events[0], ClipReady)
    guard = LoopGuard()
    assert guard.local_changed(text_fingerprint("a")) is True
    assert guard.local_changed(text_fingerprint("a")) is False

    # Receipts & delta
    rv = vectors["receipts.json"]
    rec = decode_receipt(rv["receipt"]["encoded_json_utf8"].encode("utf-8"))
    peer_b = peer_cert_from_pem(rec.signer_cert_pem)
    assert canonical_payload_bytes(rec.payload).hex() == rv["receipt"]["canonical_payload_hex"]
    assert verify_signature(peer_b, canonical_payload_bytes(rec.payload), bytes.fromhex(rec.signature_hex))
    assert len(decode_delta_index(rv["delta"]["delta_index_json_utf8"].encode("utf-8"))) == 2


def _serialize(data: dict[str, Any]) -> bytes:
    return (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sinh hoặc kiểm tra vector giao thức v1")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--write", action="store_true", help="Ghi đè toàn bộ vector JSON vào tests/vectors/protocol_v1/"
    )
    mode.add_argument(
        "--check", action="store_true", help="Kiểm tra byte-for-byte và xác thực toàn bộ vector"
    )
    args = parser.parse_args(argv)

    built = {filename: builder() for filename, builder in BUILDERS.items()}
    verify_all_in_memory(built)

    if args.write:
        VECTOR_DIR.mkdir(parents=True, exist_ok=True)
        for filename, data in built.items():
            (VECTOR_DIR / filename).write_bytes(_serialize(data))
        print(f"Đã ghi {len(built)} tệp vector vào {VECTOR_DIR}")
        return 0

    mismatches: list[str] = []
    for filename, data in built.items():
        path = VECTOR_DIR / filename
        expected_bytes = _serialize(data)
        if not path.exists():
            mismatches.append(f"thiếu tệp {path}")
            continue
        actual_bytes = path.read_bytes()
        if actual_bytes != expected_bytes:
            if actual_bytes.replace(b"\r\n", b"\n") == expected_bytes:
                mismatches.append(
                    f"lệch kết thúc dòng CRLF/LF tại {path} "
                    "(kiểm tra .gitattributes hoặc chạy git add --renormalize)"
                )
            else:
                mismatches.append(f"lệch nội dung tại {path}")

    if mismatches:
        for msg in mismatches:
            print(f"LỖI: {msg}", file=sys.stderr)
        return 1
    print(f"Hợp lệ: toàn bộ {len(built)} tệp vector khớp hoàn toàn và pass self-check.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
