"""Record ingestion, consent-checked decryption, and crypto-shredding revocation."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Claim, ClaimRevision, Record
from app.db.session import set_rls_context
from app.ledger.chain import append_ledger
from app.security.crypto import CryptoError, decrypt_record_body, encrypt_record_body
from app.security.rbac import ALL_ROLES, AccessDenied, require_agent_field, require_permission


def ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def is_record_accessible(rec: Record | None, *, role: str, purpose: str, now: datetime | None = None) -> bool:
    if rec is None:
        return False
    ts = now or datetime.now(timezone.utc)
    if rec.revoked:
        return False
    if ensure_utc(rec.expires_at) <= ts:
        return False
    if not purpose or purpose not in (rec.allowed_purposes or []):
        return False
    if not role or role not in (rec.allowed_roles or []):
        return False
    return True


def ingest_record(
    session: Session,
    *,
    kek: bytes,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    record_id: str,
    subject_id: str,
    body: str,
    allowed_purposes: list[str],
    allowed_roles: list[str],
    expires_days: int = 365,
    is_synthetic: bool = True,
) -> Record:
    require_permission(actor_role, "record:ingest")
    if not is_synthetic:
        append_ledger(
            session,
            actor_id=actor_id,
            actor_role=actor_role,
            action="denied",
            object_type="record",
            object_id=record_id,
            meta={"reason": "non_synthetic_rejected"},
            anchor_path=anchor_path,
        )
        session.commit()
        raise AccessDenied("Synthetic data only; non-synthetic records are rejected.")
    if not allowed_purposes:
        raise AccessDenied("At least one allowed purpose is required.")
    if not allowed_roles or not set(allowed_roles).issubset(ALL_ROLES):
        raise AccessDenied("allowed_roles must contain valid roles only.")

    set_rls_context(session, user_id=actor_id, role=actor_role, action="ingest")
    salt = secrets.token_hex(16)
    body_digest = hashlib.sha256((salt + body).encode("utf-8")).hexdigest()
    enc = encrypt_record_body(kek, record_id, subject_id, body)
    expires_at = datetime.now(timezone.utc) + timedelta(days=expires_days)

    rec = Record(
        id=record_id,
        subject_id=subject_id,
        body_nonce=enc.body_nonce,
        body_ciphertext=enc.body_ciphertext,
        dek_nonce=enc.dek_nonce,
        wrapped_dek=enc.wrapped_dek,
        salt=salt,
        body_sha256=body_digest,
        allowed_purposes=sorted(set(allowed_purposes)),
        allowed_roles=sorted(set(allowed_roles)),
        expires_at=expires_at,
        revoked=False,
        is_synthetic=True,
        created_by=actor_id,
    )
    session.add(rec)
    session.flush()
    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action="ingest",
        object_type="record",
        object_id=record_id,
        meta={"body_sha256": body_digest, "roles_count": len(rec.allowed_roles)},
        anchor_path=anchor_path,
    )
    return rec


def list_records_metadata(
    session: Session,
    *,
    actor_id: str,
    actor_role: str,
    purpose: str | None = None,
) -> list[dict[str, Any]]:
    require_permission(actor_role, "record:list_meta")
    set_rls_context(session, user_id=actor_id, role=actor_role, purpose=purpose or "")
    rows = session.execute(select(Record).order_by(Record.created_at.asc())).scalars().all()
    now = datetime.now(timezone.utc)
    result: list[dict[str, Any]] = []
    for rec in rows:
        # Admin may see consent metadata for governance/revocation; others only see records scoped to their role.
        if actor_role != "admin" and actor_role not in (rec.allowed_roles or []):
            continue
        if purpose and actor_role != "admin" and purpose not in (rec.allowed_purposes or []):
            continue
        result.append(
            {
                "id": rec.id,
                "subject_id": rec.subject_id,
                "allowed_purposes": rec.allowed_purposes,
                "allowed_roles": rec.allowed_roles,
                "expires_at": ensure_utc(rec.expires_at).isoformat(),
                "expired": ensure_utc(rec.expires_at) <= now,
                "revoked": rec.revoked,
                "is_synthetic": rec.is_synthetic,
                "body_sha256": rec.body_sha256,
            }
        )
    return result


def read_record_body(
    session: Session,
    *,
    kek: bytes,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    record_id: str,
    purpose: str,
    agent: str | None = None,
) -> tuple[Record, str]:
    require_permission(actor_role, "record:read_body")
    if agent is not None:
        require_agent_field(agent, "text")

    set_rls_context(session, user_id=actor_id, role=actor_role, purpose=purpose, action="read")
    rec = session.get(Record, record_id)
    if not is_record_accessible(rec, role=actor_role, purpose=purpose):
        append_ledger(
            session,
            actor_id=agent or actor_id,
            actor_role=actor_role,
            action="denied",
            object_type="record",
            object_id=record_id,
            purpose=purpose,
            meta={"reason": "consent_or_policy_denied"},
            anchor_path=anchor_path,
        )
        session.commit()
        raise AccessDenied(f"Access denied for record '{record_id}'.")

    assert rec is not None
    try:
        plaintext = decrypt_record_body(
            kek=kek,
            record_id=rec.id,
            subject_id=rec.subject_id,
            body_nonce=rec.body_nonce,
            body_ciphertext=rec.body_ciphertext,
            dek_nonce=rec.dek_nonce,
            wrapped_dek=rec.wrapped_dek,
        )
    except CryptoError as exc:
        append_ledger(
            session,
            actor_id=agent or actor_id,
            actor_role=actor_role,
            action="denied",
            object_type="record",
            object_id=record_id,
            purpose=purpose,
            meta={"reason": "decryption_failed"},
            anchor_path=anchor_path,
        )
        session.commit()
        raise AccessDenied("Record body cannot be decrypted.") from exc

    append_ledger(
        session,
        actor_id=agent or actor_id,
        actor_role=actor_role,
        action="read",
        object_type="record",
        object_id=record_id,
        purpose=purpose,
        meta={"agent": agent or "human"},
        anchor_path=anchor_path,
    )
    return rec, plaintext


def revoke_record(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    record_id: str,
    reason: str = "consent_withdrawn",
) -> dict[str, Any]:
    require_permission(actor_role, "record:revoke")
    set_rls_context(session, user_id=actor_id, role=actor_role, action="revoke")
    rec = session.get(Record, record_id)
    if rec is None:
        raise AccessDenied(f"Record '{record_id}' not found.")

    now = datetime.now(timezone.utc)
    rec.revoked = True
    rec.revoked_at = now
    # Crypto-shred ciphertext, nonces, wrapped DEK, and salt.
    rec.body_nonce = None
    rec.body_ciphertext = None
    rec.dek_nonce = None
    rec.wrapped_dek = None
    rec.salt = None

    claims = session.execute(select(Claim).where(Claim.record_id == record_id)).scalars().all()
    withdrawn_ids: list[int] = []
    for cl in claims:
        prev_status = cl.status
        prev_text = cl.claim_text
        cl.status = "withdrawn"
        cl.claim_text = None
        cl.source_excerpt = None
        cl.source_span_sha256 = None
        cl.version += 1
        withdrawn_ids.append(cl.id)
        session.add(
            ClaimRevision(
                claim_id=cl.id,
                version=cl.version,
                previous_status=prev_status,
                new_status="withdrawn",
                previous_text=None,  # Do not preserve withdrawn text!
                new_text=None,
                actor_id=actor_id,
                actor_role=actor_role,
                rationale=reason,
            )
        )
        # Also scrub prior revision texts linked to this withdrawn record.
        old_revs = session.execute(select(ClaimRevision).where(ClaimRevision.claim_id == cl.id)).scalars().all()
        for rev in old_revs:
            rev.previous_text = None
            rev.new_text = None
        _ = prev_text

    session.flush()
    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action="revoke",
        object_type="record",
        object_id=record_id,
        meta={"withdrawn_claims": len(withdrawn_ids)},
        anchor_path=anchor_path,
    )
    return {"record_id": record_id, "revoked": True, "withdrawn_claims": len(withdrawn_ids)}
