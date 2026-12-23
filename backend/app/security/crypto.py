"""AES-256-GCM envelope encryption for record bodies with crypto-shredding on revoke."""
from __future__ import annotations

import secrets
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class CryptoError(Exception):
    """Raised when encryption, decryption, or key unwrapping fails."""


@dataclass(frozen=True)
class EncryptedRecordPayload:
    body_nonce: bytes
    body_ciphertext: bytes
    dek_nonce: bytes
    wrapped_dek: bytes


def _body_aad(record_id: str, subject_id: str) -> bytes:
    return f"cm:body:v1|{record_id}|{subject_id}".encode("utf-8")


def _dek_aad(record_id: str) -> bytes:
    return f"cm:dek:v1|{record_id}".encode("utf-8")


def encrypt_record_body(
    kek: bytes, record_id: str, subject_id: str, plaintext: str
) -> EncryptedRecordPayload:
    if len(kek) != 32:
        raise CryptoError("KEK must be 32 bytes.")
    dek = secrets.token_bytes(32)
    body_nonce = secrets.token_bytes(12)
    dek_nonce = secrets.token_bytes(12)

    body_ct = AESGCM(dek).encrypt(
        body_nonce, plaintext.encode("utf-8"), _body_aad(record_id, subject_id)
    )
    wrapped_dek = AESGCM(kek).encrypt(dek_nonce, dek, _dek_aad(record_id))
    return EncryptedRecordPayload(
        body_nonce=body_nonce,
        body_ciphertext=body_ct,
        dek_nonce=dek_nonce,
        wrapped_dek=wrapped_dek,
    )


def decrypt_record_body(
    kek: bytes,
    record_id: str,
    subject_id: str,
    body_nonce: bytes | None,
    body_ciphertext: bytes | None,
    dek_nonce: bytes | None,
    wrapped_dek: bytes | None,
) -> str:
    if None in (body_nonce, body_ciphertext, dek_nonce, wrapped_dek):
        raise CryptoError("Record key material or ciphertext has been destroyed.")
    if len(kek) != 32:
        raise CryptoError("KEK must be 32 bytes.")
    try:
        dek = AESGCM(kek).decrypt(dek_nonce, wrapped_dek, _dek_aad(record_id))
        plaintext = AESGCM(dek).decrypt(
            body_nonce, body_ciphertext, _body_aad(record_id, subject_id)
        )
        return plaintext.decode("utf-8")
    except InvalidTag as exc:
        raise CryptoError("Ciphertext integrity check failed.") from exc
