"""Append-only, content-free, hash-chained ledger with truncation-detecting anchors."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import LedgerAnchor, LedgerEntry

# Transaction-scoped advisory lock key for PostgreSQL concurrent ledger serialization.
PG_LEDGER_ADVISORY_LOCK_ID = 7274819201
# Narrow lock strictly for atomic external anchor file writes (never held during DB queries).
_ANCHOR_LOCK = threading.RLock()

# Guardrail: forbid any raw text / sensitive field names from ever entering ledger metadata.
FORBIDDEN_LEDGER_KEYS = frozenset(
    {
        "body",
        "text",
        "claim_text",
        "excerpt",
        "source_excerpt",
        "email",
        "phone",
        "mobile",
        "password",
        "password_hash",
        "plaintext",
        "dek",
        "wrapped_dek",
    }
)


class LedgerContentViolation(ValueError):
    """Raised when caller attempts to log raw content or prohibited fields to the ledger."""


def _canonical(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_entry_hash(
    *,
    ts: str,
    actor_id: str,
    actor_role: str,
    action: str,
    object_type: str,
    object_id: str,
    purpose: str | None,
    salt: str,
    payload_sha256: str,
    prev_hash: str,
) -> str:
    body = {
        "ts": ts,
        "actor_id": actor_id,
        "actor_role": actor_role,
        "action": action,
        "object_type": object_type,
        "object_id": object_id,
        "purpose": purpose or "",
        "salt": salt,
        "payload_sha256": payload_sha256,
        "prev_hash": prev_hash,
    }
    return _sha256_hex(_canonical(body))


def _write_anchor_atomic(anchor_path: str, seq: int, entry_hash: str, anchored_at: str) -> None:
    with _ANCHOR_LOCK:
        target = Path(anchor_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            try:
                existing = json.loads(target.read_text(encoding="utf-8"))
                if int(existing.get("seq", -1)) >= seq:
                    return  # Never regress external anchor backwards under concurrency.
            except Exception:
                pass
        tmp = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
        tmp.write_text(
            _canonical({"seq": seq, "entry_hash": entry_hash, "anchored_at": anchored_at}),
            encoding="utf-8",
        )
        os.replace(tmp, target)


def append_ledger(
    session: Session,
    *,
    actor_id: str,
    actor_role: str,
    action: str,
    object_type: str,
    object_id: str,
    purpose: str | None = None,
    meta: dict[str, Any] | None = None,
    anchor_path: str | None = None,
    update_anchor: bool = True,
) -> LedgerEntry:
    meta_dict = meta or {}
    bad_keys = FORBIDDEN_LEDGER_KEYS.intersection(k.lower() for k in meta_dict.keys())
    if bad_keys:
        raise LedgerContentViolation(
            f"Ledger holds IDs and salted hashes only; forbidden keys: {sorted(bad_keys)}"
        )

    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.execute(
            text("SELECT pg_advisory_xact_lock(:lid)"),
            {"lid": PG_LEDGER_ADVISORY_LOCK_ID},
        )

    last = session.execute(
        select(LedgerEntry).order_by(LedgerEntry.seq.desc()).limit(1)
    ).scalar_one_or_none()
    prev_hash = last.entry_hash if last else ""

    ts = datetime.now(timezone.utc).isoformat()
    salt = secrets.token_hex(16)
    payload_sha256 = _sha256_hex(salt + _canonical(meta_dict))
    entry_hash = compute_entry_hash(
        ts=ts,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        object_type=object_type,
        object_id=object_id,
        purpose=purpose,
        salt=salt,
        payload_sha256=payload_sha256,
        prev_hash=prev_hash,
    )

    row = LedgerEntry(
        ts=ts,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        object_type=object_type,
        object_id=object_id,
        purpose=purpose,
        salt=salt,
        payload_sha256=payload_sha256,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    session.add(row)
    session.flush()

    if update_anchor:
        anchor = LedgerAnchor(seq=row.seq, entry_hash=row.entry_hash, anchored_at=ts)
        session.add(anchor)
        session.flush()
        if anchor_path:
            _write_anchor_atomic(anchor_path, row.seq, row.entry_hash, ts)
    return row


def verify_ledger(session: Session, anchor_path: str | None = None) -> dict[str, Any]:
    rows = session.execute(select(LedgerEntry).order_by(LedgerEntry.seq.asc())).scalars().all()
    by_seq: dict[int, str] = {}
    prev = ""
    for row in rows:
        expected = compute_entry_hash(
            ts=row.ts,
            actor_id=row.actor_id,
            actor_role=row.actor_role,
            action=row.action,
            object_type=row.object_type,
            object_id=row.object_id,
            purpose=row.purpose,
            salt=row.salt,
            payload_sha256=row.payload_sha256,
            prev_hash=prev,
        )
        if row.prev_hash != prev or row.entry_hash != expected:
            return {
                "valid": False,
                "reason": "hash_chain_broken",
                "broken_seq": row.seq,
                "entries": len(rows),
                "head_seq": rows[-1].seq if rows else 0,
                "head_hash": rows[-1].entry_hash if rows else "",
            }
        prev = row.entry_hash
        by_seq[row.seq] = row.entry_hash

    # Verify against DB anchor table (detects truncation even if tail rows are deleted).
    latest_anchor = session.execute(
        select(LedgerAnchor).order_by(LedgerAnchor.seq.desc()).limit(1)
    ).scalar_one_or_none()
    if latest_anchor is not None:
        if latest_anchor.seq not in by_seq or by_seq[latest_anchor.seq] != latest_anchor.entry_hash:
            return {
                "valid": False,
                "reason": "anchor_mismatch_or_truncated",
                "anchor_seq": latest_anchor.seq,
                "entries": len(rows),
                "head_seq": rows[-1].seq if rows else 0,
                "head_hash": rows[-1].entry_hash if rows else "",
            }

    # Verify against external anchor file if present.
    if anchor_path and Path(anchor_path).exists():
        try:
            ext = json.loads(Path(anchor_path).read_text(encoding="utf-8"))
            ext_seq = int(ext["seq"])
            ext_hash = str(ext["entry_hash"])
            if ext_seq not in by_seq or by_seq[ext_seq] != ext_hash:
                return {
                    "valid": False,
                    "reason": "external_anchor_mismatch_or_truncated",
                    "anchor_seq": ext_seq,
                    "entries": len(rows),
                    "head_seq": rows[-1].seq if rows else 0,
                    "head_hash": rows[-1].entry_hash if rows else "",
                }
        except Exception:
            return {
                "valid": False,
                "reason": "external_anchor_corrupted",
                "entries": len(rows),
                "head_seq": rows[-1].seq if rows else 0,
                "head_hash": rows[-1].entry_hash if rows else "",
            }

    return {
        "valid": True,
        "reason": "ok",
        "entries": len(rows),
        "head_seq": rows[-1].seq if rows else 0,
        "head_hash": rows[-1].entry_hash if rows else "",
    }
