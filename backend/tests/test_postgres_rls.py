"""Live PostgreSQL Row-Level Security (RLS) integration tests.

Runs when CONSENTMESH_TEST_POSTGRES_URL is set pointing to a migrated PostgreSQL instance
(after `alembic upgrade head`). Explicitly skipped (never faked) when no PostgreSQL server
is reachable in this environment.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

PG_URL = os.environ.get("CONSENTMESH_TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="CONSENTMESH_TEST_POSTGRES_URL not set; PostgreSQL RLS tests require a running Postgres instance.",
)


def _seed_pg_fixtures(conn) -> None:
    now = datetime.now(timezone.utc)
    exp_future = now + timedelta(days=30)
    exp_past = now - timedelta(days=1)

    conn.execute(
        text(
            "INSERT INTO records(id, subject_id, allowed_purposes, allowed_roles, expires_at, revoked, is_synthetic, created_by, created_at) "
            "VALUES (:id, :sid, :purp, :roles, :exp, :rev, true, 'pg-test', :now) "
            "ON CONFLICT (id) DO NOTHING"
        ),
        [
            {"id": "pg-active", "sid": "s1", "purp": '["research"]', "roles": '["analyst","expert"]', "exp": exp_future, "rev": False, "now": now},
            {"id": "pg-expired", "sid": "s2", "purp": '["research"]', "roles": '["analyst"]', "exp": exp_past, "rev": False, "now": now},
            {"id": "pg-revoked", "sid": "s3", "purp": '["research"]', "roles": '["analyst"]', "exp": exp_future, "rev": True, "now": now},
        ],
    )


def test_postgres_rls_denies_without_session_context():
    engine = create_engine(PG_URL, future=True)
    with engine.begin() as conn:
        _seed_pg_fixtures(conn)
        conn.execute(text("SET LOCAL ROLE consentmesh_app"))
        rows = conn.execute(text("SELECT id FROM records")).fetchall()
        assert rows == []


def test_postgres_rls_role_purpose_expiry_and_revocation_matrix():
    engine = create_engine(PG_URL, future=True)
    with engine.begin() as conn:
        _seed_pg_fixtures(conn)

    # Allowed analyst + research -> sees ONLY pg-active
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL ROLE consentmesh_app"))
        conn.execute(text("SELECT set_config('app.role','analyst',true), set_config('app.purpose','research',true)"))
        ids = [r[0] for r in conn.execute(text("SELECT id FROM records")).fetchall()]
        assert "pg-active" in ids
        assert "pg-expired" not in ids
        assert "pg-revoked" not in ids

    # Wrong role (community_reviewer) -> denied all pg-* fixtures
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL ROLE consentmesh_app"))
        conn.execute(text("SELECT set_config('app.role','community_reviewer',true), set_config('app.purpose','research',true)"))
        pg_ids = [r[0] for r in conn.execute(text("SELECT id FROM records")).fetchall() if r[0].startswith("pg-")]
        assert pg_ids == []

    # Admin without explicit allow -> denied raw record select
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL ROLE consentmesh_app"))
        conn.execute(text("SELECT set_config('app.role','admin',true), set_config('app.purpose','research',true)"))
        pg_ids = [r[0] for r in conn.execute(text("SELECT id FROM records")).fetchall() if r[0].startswith("pg-")]
        assert pg_ids == []

    # Wrong purpose -> denied all pg-* fixtures
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL ROLE consentmesh_app"))
        conn.execute(text("SELECT set_config('app.role','analyst',true), set_config('app.purpose','marketing',true)"))
        pg_ids = [r[0] for r in conn.execute(text("SELECT id FROM records")).fetchall() if r[0].startswith("pg-")]
        assert pg_ids == []


def test_postgres_ledger_append_only_for_app_role():
    engine = create_engine(PG_URL, future=True)
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL ROLE consentmesh_app"))
        with pytest.raises(ProgrammingError):
            conn.execute(text("DELETE FROM ledger"))
        conn.rollback()
