"""Kiểm thử chéo chữ ký số và chứng chỉ X.509 P-256 trong bộ vector protocol v1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from teleport.core.pairing_code import check_commitment, pairing_code
from teleport.core.receipts import canonical_payload_bytes, decode_receipt
from teleport.trust.identity import peer_cert_from_pem, verify_pairing_proof, verify_signature

VECTOR_DIR = Path(__file__).resolve().parents[1] / "vectors" / "protocol_v1"


def _load(name: str) -> dict[str, Any]:
    return json.loads((VECTOR_DIR / name).read_text(encoding="utf-8"))


def test_pairing_doc_standalone_signature_vector() -> None:
    data = _load("pairing_code.json")["protocol_doc_vector"]
    pub_bytes = bytes.fromhex(data["standalone_test_pubkey_uncompressed_hex"])
    sig_bytes = bytes.fromhex(data["standalone_test_signature_hex"])
    payload = bytes.fromhex(data["proof_payload_hex"])

    pub_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub_bytes)
    r = int.from_bytes(sig_bytes[:32], "big")
    s = int.from_bytes(sig_bytes[32:], "big")
    pub_key.verify(encode_dss_signature(r, s), payload, ec.ECDSA(hashes.SHA256()))


def test_x509_pairing_proof_vector() -> None:
    pv = _load("pairing_code.json")["x509_pairing_proof"]
    peer_a = peer_cert_from_pem(pv["initiator_cert_pem"])
    peer_b = peer_cert_from_pem(pv["responder_cert_pem"])
    assert peer_a.device_id == pv["initiator_device_id"]
    assert peer_a.fingerprint == pv["initiator_fingerprint"]
    assert peer_b.device_id == pv["responder_device_id"]
    assert peer_b.fingerprint == pv["responder_fingerprint"]

    n_a = bytes.fromhex(pv["nonce_initiator_hex"])
    n_b = bytes.fromhex(pv["nonce_responder_hex"])
    assert check_commitment(peer_b.fingerprint, n_b, pv["commitment_hex"]) is True
    assert pairing_code(peer_a.fingerprint, peer_b.fingerprint, n_a, n_b) == pv["code"]

    payload = bytes.fromhex(pv["proof_payload_hex"])
    sig = bytes.fromhex(pv["signature_hex"])
    assert verify_pairing_proof(peer_a, payload, sig) is True
    assert verify_pairing_proof(peer_b, payload, sig) is False


def test_signed_receipt_vector() -> None:
    rv = _load("receipts.json")["receipt"]
    receipt = decode_receipt(rv["encoded_json_utf8"].encode("utf-8"))
    peer_b = peer_cert_from_pem(receipt.signer_cert_pem)
    assert peer_b.device_id == receipt.payload.signer_device_id
    assert peer_b.fingerprint == receipt.payload.signer_fingerprint

    raw_payload = canonical_payload_bytes(receipt.payload)
    assert raw_payload.hex() == rv["canonical_payload_hex"]
    sig = bytes.fromhex(receipt.signature_hex)
    assert verify_signature(peer_b, raw_payload, sig) is True
