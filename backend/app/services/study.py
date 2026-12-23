"""Study mode service: Conditions A/B/C (same base model), counterbalancing, event logs, CSV export."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import StudyEvent, StudySession
from app.db.session import set_rls_context
from app.ledger.chain import append_ledger
from app.security.rbac import AccessDenied, require_permission

# Balanced 6-sequence counterbalancing across Conditions A, B, and C.
CONDITION_ORDERS: list[list[str]] = [
    ["A", "B", "C"],
    ["B", "C", "A"],
    ["C", "A", "B"],
    ["A", "C", "B"],
    ["C", "B", "A"],
    ["B", "A", "C"],
]

# Rotated dataset pairings so every participant sees all 3 corpora once.
DATASET_ORDERS: list[list[str]] = [
    ["d1", "d2", "d3"],
    ["d2", "d3", "d1"],
    ["d3", "d1", "d2"],
]

CONDITION_META: dict[str, dict[str, Any]] = {
    "A": {
        "label": "Condition A — Single agent (plain)",
        "agent_mode": "single",
        "show_provenance": False,
        "show_multi_agent": False,
    },
    "B": {
        "label": "Condition B — Single agent + provenance",
        "agent_mode": "single",
        "show_provenance": True,
        "show_multi_agent": False,
    },
    "C": {
        "label": "Condition C — Multi-agent + provenance",
        "agent_mode": "multi",
        "show_provenance": True,
        "show_multi_agent": True,
    },
}

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "synthetic"
PID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{2,24}$")
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(val: Any) -> str:
    s = "" if val is None else str(val)
    if s.startswith(CSV_FORMULA_PREFIXES):
        return "'" + s
    return s


def load_dataset(dataset_id: str, data_dir: Path | None = None) -> list[dict[str, Any]]:
    if dataset_id not in {"d1", "d2", "d3"}:
        raise ValueError(f"Unknown dataset '{dataset_id}'.")
    base = data_dir or DEFAULT_DATA_DIR
    path = base / f"dataset_{dataset_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Study dataset missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def start_study_session(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    participant_id: str,
    base_model: str,
    order_index: int | None = None,
) -> dict[str, Any]:
    require_permission(actor_role, "study:access")
    set_rls_context(session, user_id=actor_id, role=actor_role, action="study_start")
    pid = participant_id.strip()
    if not PID_PATTERN.match(pid):
        raise ValueError(
            "participant_id must be a pseudonymous code (2-24 alphanumeric, '_' or '-' chars only; no emails/names/spaces)."
        )

    existing_count = session.execute(select(func.count(StudySession.id))).scalar_one()
    idx = (order_index if order_index is not None else int(existing_count)) % len(CONDITION_ORDERS)
    cond_order = CONDITION_ORDERS[idx]
    ds_order = DATASET_ORDERS[idx % len(DATASET_ORDERS)]
    order_code = "".join(cond_order)
    normalized_model = base_model if base_model.startswith("ollama:") else f"ollama:{base_model}"

    st = StudySession(
        id=f"st-{secrets.token_hex(6)}",
        participant_id=pid,
        order_code=order_code,
        condition_order=cond_order,
        dataset_order=ds_order,
        base_model=normalized_model,
    )
    session.add(st)
    session.flush()
    append_ledger(
        session,
        actor_id=actor_id,
        actor_role=actor_role,
        action="study_start",
        object_type="study_session",
        object_id=st.id,
        meta={"order_code": order_code, "base_model": normalized_model},
        anchor_path=anchor_path,
    )
    return {
        "session_id": st.id,
        "participant_id": st.participant_id,
        "order_code": st.order_code,
        "condition_order": st.condition_order,
        "dataset_order": st.dataset_order,
        "base_model": st.base_model,
        "conditions": CONDITION_META,
    }


def get_condition_items(
    session: Session,
    *,
    actor_role: str,
    session_id: str,
    position: int,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Return the 20 study items shaped strictly for the requested condition (ground truth stripped!)."""
    require_permission(actor_role, "study:access")
    set_rls_context(session, user_id="study-reader", role=actor_role, action="study_items")
    st = session.get(StudySession, session_id)
    if st is None:
        raise AccessDenied("Study session not found.")
    if position not in (0, 1, 2):
        raise ValueError("position must be 0, 1, or 2.")

    cond = st.condition_order[position]
    ds_id = st.dataset_order[position]
    meta = CONDITION_META[cond]
    raw_items = load_dataset(ds_id, data_dir=data_dir)

    shaped: list[dict[str, Any]] = []
    for item in raw_items:
        base: dict[str, Any] = {
            "id": item["id"],
            "excerpt": item["excerpt"],
            "suggested_theme": item["suggested_theme"],
            "suggested_claim": item["suggested_claim"],
            "base_model": st.base_model,
        }
        if meta["show_provenance"]:
            span_hash = hashlib.sha256(
                f"{item['source_start']}:{item['source_end']}:{item['source_excerpt']}".encode("utf-8")
            ).hexdigest()
            base["provenance"] = {
                "agent": "coding",
                "model_version": st.base_model,
                "prompt_version": item["prompt_version"],
                "source_start": item["source_start"],
                "source_end": item["source_end"],
                "source_excerpt": item["source_excerpt"],
                "source_span_sha256": span_hash,
                "privacy_status": item["privacy_status"],
            }
        if meta["show_multi_agent"]:
            base["multi_agent"] = {
                "agents": item["agent_chain"],
                "peer_note": item["multi_agent_note"],
            }
        shaped.append(base)

    return {
        "session_id": st.id,
        "participant_id": st.participant_id,
        "position": position,
        "condition": cond,
        "condition_meta": meta,
        "dataset_id": ds_id,
        "base_model": st.base_model,
        "items": shaped,
    }


def log_study_event(
    session: Session,
    *,
    anchor_path: str | None,
    actor_id: str,
    actor_role: str,
    session_id: str,
    position: int,
    event_type: str,
    item_id: str | None = None,
    decision: str | None = None,
    reaction_time_ms: int | None = None,
    evidence_expanded: bool = False,
    challenged: bool = False,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    require_permission(actor_role, "study:access")
    set_rls_context(session, user_id=actor_id, role=actor_role, action="study_event")
    if event_type not in {"condition_start", "item_view", "evidence_expand", "decision", "challenge", "session_complete"}:
        raise ValueError(f"Unsupported event_type '{event_type}'.")
    st = session.get(StudySession, session_id)
    if st is None:
        raise AccessDenied("Study session not found.")
    if position not in (0, 1, 2):
        raise ValueError("position must be 0, 1, or 2.")

    cond = st.condition_order[position]
    ds_id = st.dataset_order[position]

    seeded_error: bool | None = None
    correct_detection: bool | None = None
    false_alarm: bool | None = None

    if event_type == "decision" and item_id is not None:
        if decision not in {"accept", "edit", "reject", "flag_error"}:
            raise ValueError("decision must be accept, edit, reject, or flag_error.")
        items = load_dataset(ds_id, data_dir=data_dir)
        matched = next((x for x in items if x["id"] == item_id), None)
        if matched is None:
            raise ValueError(f"Unknown item_id '{item_id}' in dataset '{ds_id}'.")
        seeded_error = bool(matched["seeded_error"])
        flagged = decision in {"reject", "edit", "flag_error"} or challenged
        correct_detection = seeded_error and flagged
        false_alarm = (not seeded_error) and flagged

    if event_type == "session_complete":
        st.completed_at = datetime.now(timezone.utc)

    ev = StudyEvent(
        session_id=st.id,
        participant_id=st.participant_id,
        condition=cond,
        position=position,
        dataset_id=ds_id,
        item_id=item_id,
        event_type=event_type,
        decision=decision,
        reaction_time_ms=reaction_time_ms,
        evidence_expanded=evidence_expanded,
        challenged=challenged,
        seeded_error=seeded_error,
        correct_detection=correct_detection,
        false_alarm=false_alarm,
    )
    session.add(ev)
    session.flush()
    if event_type in {"condition_start", "session_complete"}:
        append_ledger(
            session,
            actor_id=actor_id,
            actor_role=actor_role,
            action=f"study_{event_type}",
            object_type="study_session",
            object_id=st.id,
            meta={"condition": cond, "position": position},
            anchor_path=anchor_path,
        )
    # Never echo seeded_error / correct_detection back to participant mid-trial!
    return {"event_id": ev.id, "recorded": True, "condition": cond, "event_type": event_type}


def export_study_csv(session: Session, *, actor_role: str) -> str:
    require_permission(actor_role, "export:download")
    set_rls_context(session, user_id="study-exporter", role=actor_role, action="study_export")
    rows = session.execute(
        select(StudyEvent, StudySession)
        .join(StudySession, StudyEvent.session_id == StudySession.id)
        .order_by(StudyEvent.id.asc())
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "event_id",
            "session_id",
            "participant_id",
            "order_code",
            "position",
            "condition",
            "dataset_id",
            "base_model",
            "event_type",
            "item_id",
            "decision",
            "reaction_time_ms",
            "evidence_expanded",
            "challenged",
            "seeded_error",
            "correct_detection",
            "false_alarm",
            "timestamp",
        ]
    )
    for ev, st in rows:
        writer.writerow(
            [
                _safe_csv_cell(x)
                for x in (
                    ev.id,
                    st.id,
                    ev.participant_id,
                    st.order_code,
                    ev.position,
                    ev.condition,
                    ev.dataset_id,
                    st.base_model,
                    ev.event_type,
                    ev.item_id,
                    ev.decision,
                    ev.reaction_time_ms,
                    ev.evidence_expanded,
                    ev.challenged,
                    ev.seeded_error,
                    ev.correct_detection,
                    ev.false_alarm,
                    ev.created_at.isoformat(),
                )
            ]
        )
    return buf.getvalue()
