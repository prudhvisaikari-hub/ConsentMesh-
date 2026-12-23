"""Aggregate dashboard with mandatory k < 5 suppression (primary + complementary)."""
from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Claim, Record
from app.security.rbac import require_permission


def suppress_counts(counts: dict[str, int], k: int = 5) -> dict[str, int | str]:
    """Suppress any non-zero cell strictly below k, plus one complementary cell if only one is suppressed
    (so the suppressed value cannot be recovered by subtracting from the total).
    """
    out: dict[str, int | str] = dict(counts)
    suppressed = [key for key, val in counts.items() if 0 < val < k]
    if len(suppressed) == 1:
        # Secondary (complementary) suppression: pick the smallest non-suppressed non-zero cell.
        candidates = sorted(
            ((val, key) for key, val in counts.items() if val >= k),
            key=lambda pair: (pair[0], pair[1]),
        )
        if candidates:
            suppressed.append(candidates[0][1])

    label = f"<{k}"
    for key in suppressed:
        out[key] = label
    return out


def get_dashboard_summary(session: Session, *, actor_role: str, k: int = 5) -> dict[str, Any]:
    require_permission(actor_role, "dashboard:view")
    k = max(k, 5)

    records = session.execute(select(Record)).scalars().all()
    claims = session.execute(select(Claim)).scalars().all()

    active_records = sum(1 for r in records if not r.revoked)
    revoked_records = sum(1 for r in records if r.revoked)

    theme_counts = Counter(c.theme for c in claims if c.status != "withdrawn")
    status_counts = Counter(c.status for c in claims)
    agent_counts = Counter(c.agent for c in claims if c.status != "withdrawn")

    return {
        "suppression_threshold": k,
        "records": {
            "total": len(records) if len(records) >= k or len(records) == 0 else f"<{k}",
            "active": active_records if active_records >= k or active_records == 0 else f"<{k}",
            "revoked": revoked_records if revoked_records >= k or revoked_records == 0 else f"<{k}",
        },
        "claims_by_theme": suppress_counts(dict(theme_counts), k=k),
        "claims_by_status": suppress_counts(dict(status_counts), k=k),
        "claims_by_agent": suppress_counts(dict(agent_counts), k=k),
    }
