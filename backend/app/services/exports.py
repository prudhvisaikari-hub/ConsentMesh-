"""Export approval workflow with live consent re-verification on download."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Claim, ExportBatch, Record
from app.db.session import set_rls_context
from app.ledger.chain import append_ledger
from app.security.rbac import AccessDenied, require_permission
from app.services.records import ensure_utc


def _record_exportable(rec: Record | None, purpose: str, now: datetime) -> bool:
    if rec is None:
        return False
    if rec.revoked:
        return False
    if ensure_utc(rec.expires_at) <= now:
        return False
    return purpose in (rec.allowed_purposes or [])


def request_export(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    purpose: str,
) -> ExportBatch:
    require_permission(actor_role, "export:request")
    set_rls_context(session, user_id=actor_id, role=actor_role, purpose=purpose, action="export_request")
    now = datetime.now(timezone.utc)
    claims = session.execute(select(Claim).where(Claim.status == "accepted")).scalars().all()
    eligible_ids: list[int] = []
    for cl in claims:
        rec = session.get(Record, cl.record_id)
        if _record_exportable(rec, purpose, now):
            eligible_ids.append(cl.id)

    batch = ExportBatch(
        id=f"exp-{secrets.token_hex(6)}",
        purpose=purpose,
        requested_by=actor_id,
        status="pending",
        claim_ids=eligible_ids,
    )
    session.add(batch)
    session.flush()
    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action="export_request",
        object_type="export",
        object_id=batch.id,
        purpose=purpose,
        meta={"claim_count": len(eligible_ids)},
        anchor_path=anchor_path,
    )
    return batch


def approve_export(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    export_id: str,
) -> ExportBatch:
    require_permission(actor_role, "export:approve")
    set_rls_context(session, user_id=actor_id, role=actor_role, action="export_approve")
    batch = session.get(ExportBatch, export_id)
    if batch is None:
        raise AccessDenied("Export batch not found.")
    if batch.status != "pending":
        raise AccessDenied(f"Export batch already in status '{batch.status}'.")
    if batch.requested_by == actor_id:
        raise AccessDenied("Requester cannot self-approve their own export batch.")

    batch.status = "approved"
    batch.approved_by = actor_id
    batch.approved_at = datetime.now(timezone.utc)
    session.flush()
    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action="export_approve",
        object_type="export",
        object_id=batch.id,
        purpose=batch.purpose,
        meta={"claim_count": len(batch.claim_ids)},
        anchor_path=anchor_path,
    )
    return batch


def download_export(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    export_id: str,
) -> dict[str, Any]:
    require_permission(actor_role, "export:download")
    set_rls_context(session, user_id=actor_id, role=actor_role, action="export_download")
    batch = session.get(ExportBatch, export_id)
    if batch is not None:
        set_rls_context(session, user_id=actor_id, role=actor_role, purpose=batch.purpose, action="export_download")
    if batch is None or batch.status != "approved":
        append_ledger(
            session,
            actor_id=actor_id,
            actor_role=actor_role,
            action="denied",
            object_type="export",
            object_id=export_id,
            meta={"reason": "export_not_approved"},
            anchor_path=anchor_path,
        )
        session.commit()
        raise AccessDenied("Export batch is not approved for download.")

    # Always re-verify every record's live consent/expiry at download time!
    now = datetime.now(timezone.utc)
    items: list[dict[str, Any]] = []
    omitted_withdrawn_or_expired = 0
    for cid in batch.claim_ids:
        cl = session.get(Claim, cid)
        if cl is None or cl.status != "accepted":
            omitted_withdrawn_or_expired += 1
            continue
        rec = session.get(Record, cl.record_id)
        if not _record_exportable(rec, batch.purpose, now):
            omitted_withdrawn_or_expired += 1
            continue
        items.append(
            {
                "claim_id": cl.id,
                "record_id": cl.record_id,
                "theme": cl.theme,
                "claim_text": cl.claim_text,
                "source_start": cl.source_start,
                "source_end": cl.source_end,
                "source_span_sha256": cl.source_span_sha256,
                "agent": cl.agent,
                "model_version": cl.model_version,
                "prompt_version": cl.prompt_version,
                "accountable_human": cl.accountable_human,
            }
        )

    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action="export_download",
        object_type="export",
        object_id=batch.id,
        purpose=batch.purpose,
        meta={"exported": len(items), "omitted": omitted_withdrawn_or_expired},
        anchor_path=anchor_path,
    )
    return {
        "export_id": batch.id,
        "purpose": batch.purpose,
        "approved_by": batch.approved_by,
        "omitted_due_to_consent": omitted_withdrawn_or_expired,
        "items": items,
    }
