from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.security.rbac import AccessDenied, require_agent_field


def _ingest_sample(client, headers, rid="rec-1", subject="sub-1", body="Synthetic clinic note.",
                   purposes=None, roles=None, expires_days=30, is_synthetic=True):
    return client.post(
        "/api/records",
        headers=headers,
        json={
            "id": rid,
            "subject_id": subject,
            "body": body,
            "allowed_purposes": purposes if purposes is not None else ["research"],
            "allowed_roles": roles if roles is not None else ["analyst", "expert"],
            "expires_days": expires_days,
            "is_synthetic": is_synthetic,
        },
    )


def test_unauthenticated_denied(test_env):
    c = test_env["client"]
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/records").status_code == 401
    assert c.get("/api/records/rec-1?purpose=research").status_code == 401
    assert c.get("/api/claims?purpose=research").status_code == 401
    assert c.get("/api/dashboard/summary").status_code == 401
    assert c.get("/api/ledger/verify").status_code == 401


def test_bad_password_denied(test_env):
    c = test_env["client"]
    r = c.post("/api/auth/login", json={"username": "analyst", "password": "wrong-password"})
    assert r.status_code == 401


def test_cookie_post_without_csrf_denied(test_env):
    c = test_env["client"]
    r = c.post("/api/auth/login", json={"username": "analyst", "password": "synthetic-pass-123"})
    assert r.status_code == 200
    csrf = r.json()["csrf_token"]
    # Missing X-CSRF-Token header -> 403
    denied = c.post(
        "/api/records",
        json={
            "id": "r-csrf",
            "subject_id": "s1",
            "body": "synthetic text",
            "allowed_purposes": ["research"],
            "allowed_roles": ["analyst"],
        },
    )
    assert denied.status_code == 403
    # Valid CSRF header -> 201
    ok = c.post(
        "/api/records",
        headers={"X-CSRF-Token": csrf},
        json={
            "id": "r-csrf",
            "subject_id": "s1",
            "body": "synthetic text",
            "allowed_purposes": ["research"],
            "allowed_roles": ["analyst"],
        },
    )
    assert ok.status_code == 201


def test_role_matrix_deny_cases(test_env):
    c = test_env["client"]
    analyst = test_env["login"]("analyst")
    expert = test_env["login"]("expert")
    reviewer = test_env["login"]("reviewer")
    admin = test_env["login"]("admin")

    # Only analyst can ingest
    for hdr in (expert, reviewer, admin):
        assert _ingest_sample(c, hdr, rid="r-nope").status_code == 403
    assert _ingest_sample(c, analyst, rid="rec-1", roles=["analyst", "expert"]).status_code == 201

    # Non-synthetic rejected
    assert _ingest_sample(c, analyst, rid="r-real", is_synthetic=False).status_code == 403

    # Only admin can manage users
    for hdr in (analyst, expert, reviewer):
        assert c.get("/api/admin/users", headers=hdr).status_code == 403
        assert (
            c.post(
                "/api/admin/users",
                headers=hdr,
                json={"username": "xuser", "password": "strong-password", "role": "analyst"},
            ).status_code
            == 403
        )

    # Admin & community_reviewer denied raw body read when not in allowed_roles!
    assert c.get("/api/records/rec-1?purpose=research", headers=admin).status_code == 403
    assert c.get("/api/records/rec-1?purpose=research", headers=reviewer).status_code == 403
    # Allowed roles succeed for right purpose, denied for wrong purpose
    assert c.get("/api/records/rec-1?purpose=research", headers=analyst).status_code == 200
    assert c.get("/api/records/rec-1?purpose=research", headers=expert).status_code == 200
    assert c.get("/api/records/rec-1?purpose=marketing", headers=analyst).status_code == 403
    assert c.get("/api/records/does-not-exist?purpose=research", headers=analyst).status_code == 403

    # Only admin can revoke
    for hdr in (analyst, expert, reviewer):
        assert c.post("/api/records/rec-1/revoke", headers=hdr, json={}).status_code == 403

    # Ledger verify & events denied for analyst and community_reviewer
    for hdr in (analyst, reviewer):
        assert c.get("/api/ledger/verify", headers=hdr).status_code == 403
        assert c.get("/api/ledger/events", headers=hdr).status_code == 403


def test_expired_and_revoked_denied(test_env):
    c = test_env["client"]
    analyst = test_env["login"]("analyst")
    admin = test_env["login"]("admin")

    assert _ingest_sample(c, analyst, rid="r-exp", expires_days=-1).status_code == 201
    assert c.get("/api/records/r-exp?purpose=research", headers=analyst).status_code == 403

    assert _ingest_sample(c, analyst, rid="r-rev", expires_days=30).status_code == 201
    assert c.get("/api/records/r-rev?purpose=research", headers=analyst).status_code == 200
    assert c.post("/api/records/r-rev/revoke", headers=admin, json={"reason": "withdrawn"}).status_code == 200
    assert c.get("/api/records/r-rev?purpose=research", headers=analyst).status_code == 403


def test_export_approval_deny_cases(test_env):
    c = test_env["client"]
    analyst = test_env["login"]("analyst")
    expert = test_env["login"]("expert")
    reviewer = test_env["login"]("reviewer")

    assert _ingest_sample(c, analyst, rid="r-e1", body="Distance to clinic is far.").status_code == 201
    prop = c.post(
        "/api/claims",
        headers=analyst,
        json={
            "record_id": "r-e1",
            "purpose": "research",
            "theme": "access",
            "claim_text": "Distance barrier",
            "source_start": 0,
            "source_end": 26,
            "source_excerpt": "Distance to clinic is far.",
            "agent": "coding",
            "model_version": "test-model-0",
            "prompt_version": "v1.0",
        },
    )
    assert prop.status_code == 201
    cid = prop.json()["id"]

    # Reviewer cannot propose claim or request/approve/download export
    assert c.post("/api/exports", headers=reviewer, json={"purpose": "research"}).status_code == 403

    # Accept claim as expert
    dec = c.post(
        f"/api/claims/{cid}/decide",
        headers=expert,
        json={"purpose": "research", "decision": "accept"},
    )
    assert dec.status_code == 200

    # Analyst requests export
    req = c.post("/api/exports", headers=analyst, json={"purpose": "research"})
    assert req.status_code == 201
    eid = req.json()["id"]

    # Unapproved download denied
    assert c.get(f"/api/exports/{eid}/download", headers=analyst).status_code == 403
    # Analyst cannot approve
    assert c.post(f"/api/exports/{eid}/approve", headers=analyst).status_code == 403
    # Reviewer cannot approve
    assert c.post(f"/api/exports/{eid}/approve", headers=reviewer).status_code == 403
    # Expert approves -> download works
    assert c.post(f"/api/exports/{eid}/approve", headers=expert).status_code == 200
    assert c.get(f"/api/exports/{eid}/download", headers=reviewer).status_code == 403
    dl = c.get(f"/api/exports/{eid}/download", headers=analyst)
    assert dl.status_code == 200
    assert len(dl.json()["items"]) == 1


def test_agent_field_allowlist():
    with pytest.raises(AccessDenied):
        require_agent_field("synthesis", "text")
    with pytest.raises(AccessDenied):
        require_agent_field("contradiction", "text")
    require_agent_field("coding", "text")
    require_agent_field("synthesis", "claim")


def test_non_local_ollama_url_rejected():
    with pytest.raises(ValidationError):
        Settings(ollama_base_url="https://api.openai.com/v1")
    with pytest.raises(ValidationError):
        Settings(ollama_base_url="http://example.com:11434")
    ok = Settings(ollama_base_url="http://127.0.0.1:11434")
    assert ok.ollama_base_url == "http://127.0.0.1:11434"
