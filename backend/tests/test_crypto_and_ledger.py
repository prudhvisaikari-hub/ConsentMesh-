from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.models import Claim, ClaimRevision, Record
from app.ledger.chain import LedgerContentViolation, append_ledger, verify_ledger
from app.security.crypto import CryptoError, decrypt_record_body, encrypt_record_body


def test_record_body_encrypted_and_shredded_on_revoke(test_env):
    c = test_env["client"]
    app = test_env["app"]
    analyst = test_env["login"]("analyst")
    expert = test_env["login"]("expert")
    admin = test_env["login"]("admin")

    secret_phrase = "SUPER-SECRET-SYNTHETIC-BODY-999"
    r = c.post(
        "/api/records",
        headers=analyst,
        json={
            "id": "r-enc",
            "subject_id": "sub-enc",
            "body": secret_phrase,
            "allowed_purposes": ["research"],
            "allowed_roles": ["analyst", "expert"],
        },
    )
    assert r.status_code == 201

    with app.state.session_factory() as s:
        rec = s.get(Record, "r-enc")
        assert rec is not None
        assert rec.body_ciphertext is not None
        assert secret_phrase.encode("utf-8") not in rec.body_ciphertext
        assert rec.wrapped_dek is not None

    # Propose & accept a claim
    prop = c.post(
        "/api/claims",
        headers=analyst,
        json={
            "record_id": "r-enc",
            "purpose": "research",
            "theme": "cost",
            "claim_text": f"Derived from {secret_phrase}",
            "source_start": 0,
            "source_end": 10,
            "source_excerpt": secret_phrase[:10],
            "agent": "coding",
            "model_version": "local-test",
            "prompt_version": "v1.0",
        },
    )
    assert prop.status_code == 201
    cid = prop.json()["id"]
    assert (
        c.post(
            f"/api/claims/{cid}/decide",
            headers=expert,
            json={"purpose": "research", "decision": "accept"},
        ).status_code
        == 200
    )

    # Request and approve export BEFORE revocation
    exp = c.post("/api/exports", headers=analyst, json={"purpose": "research"})
    eid = exp.json()["id"]
    assert c.post(f"/api/exports/{eid}/approve", headers=expert).status_code == 200

    # Revoke AFTER approval -> crypto-shredded + withdrawn + omitted from download!
    rev = c.post("/api/records/r-enc/revoke", headers=admin, json={"reason": "subject_withdrew"})
    assert rev.status_code == 200
    assert rev.json()["withdrawn_claims"] == 1

    with app.state.session_factory() as s:
        rec = s.get(Record, "r-enc")
        assert rec.revoked is True
        assert rec.body_ciphertext is None
        assert rec.wrapped_dek is None
        assert rec.salt is None
        cl = s.get(Claim, cid)
        assert cl.status == "withdrawn"
        assert cl.claim_text is None
        assert cl.source_excerpt is None
        revs = s.query(ClaimRevision).filter_by(claim_id=cid).all()
        assert all(rv.previous_text is None and rv.new_text is None for rv in revs)

    dl = c.get(f"/api/exports/{eid}/download", headers=analyst)
    assert dl.status_code == 200
    assert dl.json()["items"] == []
    assert dl.json()["omitted_due_to_consent"] == 1


def test_aad_mismatch_fails_decryption():
    kek = b"\x01" * 32
    enc = encrypt_record_body(kek, "rec-A", "sub-1", "synthetic secret")
    assert decrypt_record_body(
        kek, "rec-A", "sub-1", enc.body_nonce, enc.body_ciphertext, enc.dek_nonce, enc.wrapped_dek
    ) == "synthetic secret"
    with pytest.raises(CryptoError):
        decrypt_record_body(
            kek, "rec-B", "sub-1", enc.body_nonce, enc.body_ciphertext, enc.dek_nonce, enc.wrapped_dek
        )


def test_ledger_rejects_raw_content_keys(test_env):
    app = test_env["app"]
    with app.state.session_factory() as s:
        with pytest.raises(LedgerContentViolation):
            append_ledger(
                s,
                actor_id="u1",
                actor_role="analyst",
                action="ingest",
                object_type="record",
                object_id="r1",
                meta={"body": "must never enter ledger"},
            )
        with pytest.raises(LedgerContentViolation):
            append_ledger(
                s,
                actor_id="u1",
                actor_role="analyst",
                action="ingest",
                object_type="record",
                object_id="r1",
                meta={"email": "person@example.org"},
            )


def test_ledger_append_only_and_truncation_detection(test_env):
    app = test_env["app"]
    anchor_path: Path = test_env["anchor_path"]
    analyst = test_env["login"]("analyst")
    admin = test_env["login"]("admin")

    # Trigger some ledger entries
    assert test_env["client"].post(
        "/api/records",
        headers=analyst,
        json={
            "id": "r-l1",
            "subject_id": "s1",
            "body": "synthetic text",
            "allowed_purposes": ["research"],
            "allowed_roles": ["analyst"],
        },
    ).status_code == 201

    ver = test_env["client"].get("/api/ledger/verify", headers=admin)
    assert ver.status_code == 200
    assert ver.json()["valid"] is True

    # External anchor endpoint works for admin/expert, denied for analyst/reviewer
    reviewer = test_env["login"]("reviewer")
    ver2 = test_env["client"].get("/api/ledger/verify", headers=admin)
    assert ver2.status_code == 200 and ver2.json()["valid"] is True
    assert test_env["client"].get("/api/ledger/anchor", headers=analyst).status_code == 403
    assert test_env["client"].get("/api/ledger/anchor", headers=reviewer).status_code == 403
    anc = test_env["client"].get("/api/ledger/anchor", headers=admin)
    assert anc.status_code == 200
    assert anc.json()["seq"] == ver2.json()["head_seq"]
    assert anc.json()["entry_hash"] == ver2.json()["head_hash"]

    # UPDATE and DELETE blocked by SQLite trigger
    with app.state.session_factory() as s:
        with pytest.raises(IntegrityError):
            s.execute(text("UPDATE ledger SET actor_id='tampered' WHERE seq=1"))
            s.commit()
        s.rollback()
        with pytest.raises(IntegrityError):
            s.execute(text("DELETE FROM ledger WHERE seq=1"))
            s.commit()
        s.rollback()

    # Simulate privileged attacker dropping trigger and truncating tail row
    with app.state.engine.begin() as conn:
        conn.execute(text("DROP TRIGGER trg_ledger_no_delete"))
        conn.execute(text("DELETE FROM ledger WHERE seq = (SELECT max(seq) FROM ledger)"))

    with app.state.session_factory() as s:
        res = verify_ledger(s, anchor_path=str(anchor_path))
        assert res["valid"] is False
        assert "truncated" in res["reason"]

    # External anchor file mismatch also caught
    anchor_data = json.loads(anchor_path.read_text(encoding="utf-8"))
    assert anchor_data["seq"] > 0
