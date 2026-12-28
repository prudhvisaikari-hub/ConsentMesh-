"""Live-server reliability tests:
1. Full lifecycle demo executed 50 consecutive times against a real Uvicorn server.
2. Immediate read after consent withdrawal (proves commit-before-response via scope='function').
3. Concurrent ledger writes against a real multi-threaded Uvicorn server (ledger stays valid).
4. Denied audit rows (401 login_denied, 403 read denied) persist instead of rolling back.
5. Concurrent ledger writes on PostgreSQL (runs when CONSENTMESH_TEST_POSTGRES_URL is set).
"""
from __future__ import annotations

import base64
import concurrent.futures
import os
import secrets
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db.seed import seed_synthetic_users
from app.ledger.chain import append_ledger, verify_ledger
from app.main import create_app


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def live_server(tmp_path: Path):
    db_path = tmp_path / "live_rel.db"
    anchor_path = tmp_path / "live_anchor.json"
    kek = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    settings = Settings(
        env="test",
        database_url=f"sqlite:///{db_path.as_posix()}",
        jwt_secret=secrets.token_urlsafe(32),
        kek_b64=kek,
        ledger_anchor_path=str(anchor_path),
        cookie_secure=False,
    )
    app = create_app(settings)
    with app.state.session_factory() as s:
        seed_synthetic_users(s, password="synthetic-pass-123")
        s.commit()

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    while time.time() < deadline:
        try:
            if httpx.get(f"{base_url}/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            time.sleep(0.05)
    else:
        server.should_exit = True
        raise RuntimeError("Live Uvicorn server failed to start.")

    yield {"base_url": base_url, "anchor_path": anchor_path, "app": app}
    server.should_exit = True
    thread.join(timeout=5.0)


def _login(base_url: str, username: str, password: str = "synthetic-pass-123") -> dict[str, str]:
    r = httpx.post(f"{base_url}/api/auth/login", json={"username": username, "password": password}, timeout=10.0)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_lifecycle_demo_50_times_against_live_server(live_server):
    url = live_server["base_url"]
    analyst = _login(url, "analyst")
    expert = _login(url, "expert")
    admin = _login(url, "admin")

    with httpx.Client(base_url=url, timeout=15.0) as c:
        for i in range(50):
            rid = f"rel-{i:03d}"
            r_ing = c.post(
                "/api/records",
                headers=analyst,
                json={
                    "id": rid,
                    "subject_id": f"sub-{i:03d}",
                    "body": f"Synthetic clinic visit note {i}.",
                    "allowed_purposes": ["research"],
                    "allowed_roles": ["analyst", "expert"],
                    "is_synthetic": True,
                },
            )
            assert r_ing.status_code == 201, r_ing.text

            cl = c.post(
                "/api/claims",
                headers=analyst,
                json={
                    "record_id": rid,
                    "purpose": "research",
                    "theme": "access",
                    "claim_text": f"Synthetic claim {i}",
                    "source_start": 0,
                    "source_end": 16,
                    "source_excerpt": "Synthetic clinic",
                    "agent": "coding",
                    "model_version": "test-v1",
                    "prompt_version": "coding-v1.1",
                },
            )
            assert cl.status_code == 201, cl.text
            cid = cl.json()["id"]

            assert c.post(
                f"/api/claims/{cid}/decide",
                headers=expert,
                json={"purpose": "research", "decision": "accept"},
            ).status_code == 200

            eid = c.post("/api/exports", headers=analyst, json={"purpose": "research"}).json()["id"]
            assert c.post(f"/api/exports/{eid}/approve", headers=expert).status_code == 200
            before = c.get(f"/api/exports/{eid}/download", headers=analyst).json()
            assert any(x["record_id"] == rid for x in before["items"])

            assert c.post(f"/api/records/{rid}/revoke", headers=admin, json={"reason": "withdrawn"}).status_code == 200
            # Immediate read after withdrawal must be 403!
            assert c.get(f"/api/records/{rid}?purpose=research", headers=analyst).status_code == 403
            after = c.get(f"/api/exports/{eid}/download", headers=analyst).json()
            assert not any(x["record_id"] == rid for x in after["items"])
            assert after["omitted_due_to_consent"] >= 1

        lv = c.get("/api/ledger/verify", headers=admin).json()
        assert lv["valid"] is True, lv
        events = c.get("/api/ledger/events", headers=admin).json()
        denied_reads = [e for e in events if e["action"] == "denied" and e["object_type"] == "record"]
        assert len(denied_reads) >= 50


def test_immediate_read_after_revoke_and_denied_audit_persists(live_server):
    url = live_server["base_url"]
    analyst = _login(url, "analyst")
    admin = _login(url, "admin")

    # Bad login must persist login_denied in the ledger
    bad = httpx.post(f"{url}/api/auth/login", json={"username": "analyst", "password": "wrong-password"}, timeout=10.0)
    assert bad.status_code == 401

    for i in range(30):
        rid = f"imm-{i:02d}"
        with httpx.Client(base_url=url, timeout=10.0) as c1, httpx.Client(base_url=url, timeout=10.0) as c2:
            assert c1.post(
                "/api/records",
                headers=analyst,
                json={
                    "id": rid,
                    "subject_id": f"s-{i}",
                    "body": "Immediate withdrawal check.",
                    "allowed_purposes": ["research"],
                    "allowed_roles": ["analyst"],
                },
            ).status_code == 201
            assert c2.get(f"/api/records/{rid}?purpose=research", headers=analyst).status_code == 200
            assert c1.post(f"/api/records/{rid}/revoke", headers=admin, json={"reason": "immediate"}).status_code == 200
            # Separate connection immediately reads right after 200 response
            assert c2.get(f"/api/records/{rid}?purpose=research", headers=analyst).status_code == 403

    lv = httpx.get(f"{url}/api/ledger/verify", headers=admin, timeout=10.0).json()
    assert lv["valid"] is True, lv
    events = httpx.get(f"{url}/api/ledger/events", headers=admin, timeout=10.0).json()
    assert any(e["action"] == "login_denied" for e in events)
    assert sum(1 for e in events if e["action"] == "denied" and e["object_type"] == "record") >= 30


def test_concurrent_ledger_writes_live_server(live_server):
    url = live_server["base_url"]
    analyst = _login(url, "analyst")
    admin = _login(url, "admin")

    def worker(idx: int) -> tuple[int, int]:
        with httpx.Client(base_url=url, timeout=20.0) as c:
            r1 = c.post(
                "/api/records",
                headers=analyst,
                json={
                    "id": f"conc-{idx:02d}",
                    "subject_id": f"sc-{idx:02d}",
                    "body": f"Concurrent synthetic note {idx}.",
                    "allowed_purposes": ["research"],
                    "allowed_roles": ["analyst"],
                },
            )
            r2 = c.get(f"/api/records/conc-{idx:02d}?purpose=marketing", headers=analyst)  # denied -> persisted!
            return r1.status_code, r2.status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(worker, range(24)))

    assert all(s1 == 201 and s2 == 403 for s1, s2 in results), results
    lv = httpx.get(f"{url}/api/ledger/verify", headers=admin, timeout=10.0).json()
    assert lv["valid"] is True, lv


@pytest.mark.skipif(
    not os.environ.get("CONSENTMESH_TEST_POSTGRES_URL"),
    reason="CONSENTMESH_TEST_POSTGRES_URL not set; PostgreSQL concurrent ledger test requires live Postgres.",
)
def test_concurrent_ledger_writes_postgres():
    pg_url = os.environ["CONSENTMESH_TEST_POSTGRES_URL"]
    engine = create_engine(pg_url, pool_size=16, max_overflow=16, future=True)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    def write_one(idx: int) -> int:
        with factory() as s:
            row = append_ledger(
                s,
                actor_id=f"pg-w-{idx}",
                actor_role="analyst",
                action="pg_concurrency_test",
                object_type="record",
                object_id=f"pg-c-{idx}",
            )
            s.commit()
            return row.seq

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        seqs = list(pool.map(write_one, range(48)))

    assert len(set(seqs)) == 48
    with factory() as s:
        res = verify_ledger(s)
        assert res["valid"] is True, res
