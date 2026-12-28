"""Claims lifecycle: propose with full provenance, accept/edit/reject, challenge, revisions."""
from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Claim, ClaimChallenge, ClaimRevision, Record
from app.db.session import set_rls_context
from app.ledger.chain import append_ledger
from app.security.rbac import AccessDenied, require_permission
from app.services.records import is_record_accessible

ALLOWED_CLAIM_STATUSES = {"proposed", "accepted", "edited", "rejected", "challenged", "withdrawn"}


def _claim_to_dict(c: Claim) -> dict[str, Any]:
    return {
        "id": c.id,
        "record_id": c.record_id,
        "theme": c.theme,
        "claim_text": c.claim_text,
        "source_start": c.source_start,
        "source_end": c.source_end,
        "source_excerpt": c.source_excerpt,
        "source_span_sha256": c.source_span_sha256,
        "agent": c.agent,
        "model_version": c.model_version,
        "prompt_version": c.prompt_version,
        "status": c.status,
        "accountable_human": c.accountable_human,
        "version": c.version,
        "disagrees_with_claim_id": c.disagrees_with_claim_id,
    }


def create_claim(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    record_id: str,
    purpose: str,
    theme: str,
    claim_text: str,
    source_start: int,
    source_end: int,
    source_excerpt: str,
    agent: str,
    model_version: str,
    prompt_version: str,
    disagrees_with_claim_id: int | None = None,
) -> Claim:
    require_permission(actor_role, "claim:propose")
    set_rls_context(session, user_id=actor_id, role=actor_role, purpose=purpose, action="propose")
    rec = session.get(Record, record_id)
    if not is_record_accessible(rec, role=actor_role, purpose=purpose):
        append_ledger(
            session,
            actor_id=actor_id,
            actor_role=actor_role,
            action="denied",
            object_type="record",
            object_id=record_id,
            purpose=purpose,
            meta={"reason": "claim_propose_denied"},
            anchor_path=anchor_path,
        )
        session.commit()
        raise AccessDenied(f"Cannot propose claim for inaccessible record '{record_id}'.")

    if source_start < 0 or source_end < source_start:
        raise ValueError("Invalid source span offsets.")
    span_hash = hashlib.sha256(f"{source_start}:{source_end}:{source_excerpt}".encode("utf-8")).hexdigest()

    cl = Claim(
        record_id=record_id,
        theme=theme,
        claim_text=claim_text,
        source_start=source_start,
        source_end=source_end,
        source_excerpt=source_excerpt,
        source_span_sha256=span_hash,
        agent=agent,
        model_version=model_version,
        prompt_version=prompt_version,
        status="proposed",
        accountable_human=None,
        version=1,
        disagrees_with_claim_id=disagrees_with_claim_id,
    )
    session.add(cl)
    session.flush()
    session.add(
        ClaimRevision(
            claim_id=cl.id,
            version=1,
            previous_status=None,
            new_status="proposed",
            previous_text=None,
            new_text=claim_text,
            actor_id=agent,
            actor_role="agent",
            rationale=f"proposed_by:{agent}:{model_version}:{prompt_version}",
        )
    )
    session.flush()
    append_ledger(
        session,
        actor_id=agent,
        actor_role="agent",
        action="propose",
        object_type="claim",
        object_id=str(cl.id),
        purpose=purpose,
        meta={
            "record_id": record_id,
            "source_span_sha256": span_hash,
            "model_version": model_version,
            "prompt_version": prompt_version,
        },
        anchor_path=anchor_path,
    )
    return cl


def list_claims(
    session: Session,
    *,
    actor_id: str,
    actor_role: str,
    purpose: str,
) -> list[dict[str, Any]]:
    require_permission(actor_role, "claim:list")
    set_rls_context(session, user_id=actor_id, role=actor_role, purpose=purpose)
    rows = session.execute(
        select(Claim).where(Claim.status != "withdrawn").order_by(Claim.id.asc())
    ).scalars().all()
    out: list[dict[str, Any]] = []
    for cl in rows:
        rec = session.get(Record, cl.record_id)
        if not is_record_accessible(rec, role=actor_role, purpose=purpose):
            continue
        item = _claim_to_dict(cl)
        challenges = session.execute(
            select(ClaimChallenge).where(ClaimChallenge.claim_id == cl.id).order_by(ClaimChallenge.id.asc())
        ).scalars().all()
        item["challenges"] = [
            {
                "id": ch.id,
                "challenger_id": ch.challenger_id,
                "challenger_role": ch.challenger_role,
                "reason": ch.reason,
                "status": ch.status,
            }
            for ch in challenges
        ]
        out.append(item)
    return out


def decide_claim(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    claim_id: int,
    purpose: str,
    decision: str,
    edited_text: str | None = None,
    rationale: str | None = None,
) -> dict[str, Any]:
    if decision not in {"accept", "edit", "reject"}:
        raise ValueError("decision must be 'accept', 'edit', or 'reject'.")
    require_permission(actor_role, "claim:edit" if decision == "edit" else "claim:decide")
    set_rls_context(session, user_id=actor_id, role=actor_role, purpose=purpose, action=decision)

    cl = session.get(Claim, claim_id)
    if cl is None or cl.status == "withdrawn":
        raise AccessDenied("Claim is not available for review.")
    rec = session.get(Record, cl.record_id)
    if not is_record_accessible(rec, role=actor_role, purpose=purpose):
        append_ledger(
            session,
            actor_id=actor_id,
            actor_role=actor_role,
            action="denied",
            object_type="claim",
            object_id=str(claim_id),
            purpose=purpose,
            meta={"reason": "claim_decide_consent_denied"},
            anchor_path=anchor_path,
        )
        session.commit()
        raise AccessDenied("Consent denied for claim's source record.")
    if cl.status not in {"proposed", "challenged", "edited"}:
        raise AccessDenied(f"Claim in status '{cl.status}' is not open for decision.")

    prev_status = cl.status
    prev_text = cl.claim_text
    if decision == "accept":
        cl.status = "accepted"
    elif decision == "reject":
        cl.status = "rejected"
    else:
        if not edited_text or not edited_text.strip():
            raise ValueError("edited_text is required when decision='edit'.")
        cl.claim_text = edited_text.strip()
        cl.status = "accepted"

    cl.accountable_human = actor_id
    cl.version += 1
    session.add(
        ClaimRevision(
            claim_id=cl.id,
            version=cl.version,
            previous_status=prev_status,
            new_status=cl.status,
            previous_text=prev_text,
            new_text=cl.claim_text,
            actor_id=actor_id,
            actor_role=actor_role,
            rationale=rationale or decision,
        )
    )
    session.flush()
    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action=decision,
        object_type="claim",
        object_id=str(cl.id),
        purpose=purpose,
        meta={"version": cl.version, "new_status": cl.status},
        anchor_path=anchor_path,
    )
    return _claim_to_dict(cl)


def challenge_claim(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    claim_id: int,
    purpose: str,
    reason: str,
) -> dict[str, Any]:
    require_permission(actor_role, "claim:challenge")
    set_rls_context(session, user_id=actor_id, role=actor_role, purpose=purpose, action="challenge")
    cl = session.get(Claim, claim_id)
    if cl is None or cl.status == "withdrawn":
        raise AccessDenied("Claim is not available.")
    rec = session.get(Record, cl.record_id)
    if not is_record_accessible(rec, role=actor_role, purpose=purpose):
        raise AccessDenied("Consent denied for claim's source record.")
    if not reason.strip():
        raise ValueError("Challenge reason is required.")

    prev_status = cl.status
    cl.status = "challenged"
    cl.version += 1
    ch = ClaimChallenge(
        claim_id=cl.id,
        challenger_id=actor_id,
        challenger_role=actor_role,
        reason=reason.strip(),
        status="open",
    )
    session.add(ch)
    session.add(
        ClaimRevision(
            claim_id=cl.id,
            version=cl.version,
            previous_status=prev_status,
            new_status="challenged",
            previous_text=cl.claim_text,
            new_text=cl.claim_text,
            actor_id=actor_id,
            actor_role=actor_role,
            rationale="challenge_raised",
        )
    )
    session.flush()
    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action="challenge",
        object_type="claim",
        object_id=str(cl.id),
        purpose=purpose,
        meta={"challenge_id": ch.id, "version": cl.version},
        anchor_path=anchor_path,
    )
    return {"challenge_id": ch.id, "claim_id": cl.id, "status": cl.status}


def get_claim_revisions(
    session: Session,
    *,
    actor_role: str,
    claim_id: int,
) -> list[dict[str, Any]]:
    require_permission(actor_role, "claim:revisions")
    set_rls_context(session, user_id="reader", role=actor_role, action="revisions")
    rows = session.execute(
        select(ClaimRevision).where(ClaimRevision.claim_id == claim_id).order_by(ClaimRevision.version.asc())
    ).scalars().all()
    return [
        {
            "version": r.version,
            "previous_status": r.previous_status,
            "new_status": r.new_status,
            "previous_text": r.previous_text,
            "new_text": r.new_text,
            "actor_id": r.actor_id,
            "actor_role": r.actor_role,
            "rationale": r.rationale,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
