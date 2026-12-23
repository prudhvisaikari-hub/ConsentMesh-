"""End-to-end lifecycle test: upload -> agent run -> review -> approved export -> consent withdrawal."""
from __future__ import annotations

import json
from typing import Any


class DemoFakeLLM:
    model_version = "ollama:demo-local-v1"

    def __init__(self, responses: list[dict[str, Any]]):
        self._responses = list(responses)

    def generate_json(self, *, system_prompt: str, data_payload: str) -> dict[str, Any]:
        return self._responses.pop(0)


def test_full_lifecycle_upload_to_approved_export_to_withdrawal(test_env):
    c = test_env["client"]
    app = test_env["app"]
    analyst = test_env["login"]("analyst")
    expert = test_env["login"]("expert")
    reviewer = test_env["login"]("reviewer")
    admin = test_env["login"]("admin")

    # 1. Analyst uploads a synthetic record (with synthetic PII to verify redaction).
    body = "The clinic is two buses away and costs too much. Contact test@example.org."
    ing = c.post(
        "/api/records",
        headers=analyst,
        json={
            "id": "demo-r1",
            "subject_id": "demo-sub1",
            "body": body,
            "allowed_purposes": ["research"],
            "allowed_roles": ["analyst", "expert", "community_reviewer"],
            "is_synthetic": True,
        },
    )
    assert ing.status_code == 201, ing.text

    # 2. Run deterministic agent pipeline on mocked local Ollama.
    app.state.llm_client = DemoFakeLLM(
        [
            {"language_guess": "en", "suggested_topics": ["access", "cost"], "notes": "One synthetic excerpt."},
            {
                "claims": [
                    {
                        "theme": "access",
                        "claim_text": "Two-bus travel required to reach the clinic.",
                        "source_excerpt": "The clinic is two buses away",
                    }
                ]
            },
            {"syntheses": [{"theme": "access", "summary": "Transit distance barrier.", "supporting_claim_ids": [1]}]},
        ]
    )
    run_resp = c.post("/api/agents/run/demo-r1", headers=analyst, json={"purpose": "research"})
    assert run_resp.status_code == 200, run_resp.text
    claim_id = run_resp.json()["persisted_claim_ids"][0]
    assert run_resp.json()["audit_report"]["redactions_by_category"].get("email") == 1

    # 3. Community reviewer challenges; expert reviews revision history and accepts.
    ch = c.post(
        f"/api/claims/{claim_id}/challenge",
        headers=reviewer,
        json={"purpose": "research", "reason": "Verify travel time during peak hours."},
    )
    assert ch.status_code == 200

    acc = c.post(
        f"/api/claims/{claim_id}/decide",
        headers=expert,
        json={"purpose": "research", "decision": "accept", "rationale": "Verified against source span."},
    )
    assert acc.status_code == 200
    assert acc.json()["accountable_human"] is not None

    revs = c.get(f"/api/claims/{claim_id}/revisions", headers=reviewer)
    assert revs.status_code == 200
    assert len(revs.json()) == 3  # proposed -> challenged -> accepted

    # 4. Analyst requests export -> unapproved download denied -> expert approves -> download succeeds.
    exp = c.post("/api/exports", headers=analyst, json={"purpose": "research"})
    assert exp.status_code == 201
    eid = exp.json()["id"]
    assert c.get(f"/api/exports/{eid}/download", headers=analyst).status_code == 403
    assert c.post(f"/api/exports/{eid}/approve", headers=expert).status_code == 200

    dl_before = c.get(f"/api/exports/{eid}/download", headers=analyst)
    assert dl_before.status_code == 200
    assert len(dl_before.json()["items"]) == 1
    assert dl_before.json()["items"][0]["record_id"] == "demo-r1"

    # 5. Admin withdraws consent (crypto-shreds body + key, withdraws claim).
    rev = c.post("/api/records/demo-r1/revoke", headers=admin, json={"reason": "participant_withdrew"})
    assert rev.status_code == 200
    assert rev.json()["withdrawn_claims"] == 1

    # 6. Record read is denied, claims list is empty, re-downloading approved export omits record!
    assert c.get("/api/records/demo-r1?purpose=research", headers=analyst).status_code == 403
    assert c.get("/api/claims?purpose=research", headers=expert).json() == []
    dl_after = c.get(f"/api/exports/{eid}/download", headers=analyst)
    assert dl_after.status_code == 200
    assert dl_after.json()["items"] == []
    assert dl_after.json()["omitted_due_to_consent"] == 1

    # 7. Ledger is intact and contains ZERO raw record text or email!
    ver = c.get("/api/ledger/verify", headers=admin)
    assert ver.status_code == 200
    assert ver.json()["valid"] is True
    events = c.get("/api/ledger/events", headers=admin).json()
    raw_ledger = json.dumps(events)
    assert "two buses" not in raw_ledger
    assert "test@example.org" not in raw_ledger
