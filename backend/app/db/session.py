"""Database engine, session management, SQLite triggers, and PostgreSQL RLS context binding."""
from __future__ import annotations

import threading

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base

# Serializes SQLite request transactions so hash-chain ledger appends never fork or deadlock.
# Use Lock (not RLock) because FastAPI/AnyIO threadpools may enter/exit a sync generator on different threads.
SQLITE_TX_LOCK = threading.Lock()


def build_engine(database_url: str) -> Engine:
    is_sqlite = database_url.startswith("sqlite")
    is_memory = ":memory:" in database_url
    connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
    engine = create_engine(database_url, connect_args=connect_args, future=True)

    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=30000;")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.close()

    return engine


def init_schema(engine: Engine) -> None:
    """Create tables and install append-only ledger triggers for SQLite dev/test runs.
    PostgreSQL deployments apply Alembic migration 0001_initial.py with full RLS policies.
    """
    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TRIGGER IF NOT EXISTS trg_ledger_no_update
                    BEFORE UPDATE ON ledger
                    BEGIN
                        SELECT RAISE(ABORT, 'ledger is append-only');
                    END;
                    """
                )
            )
            conn.execute(
                text(
                    """
                    CREATE TRIGGER IF NOT EXISTS trg_ledger_no_delete
                    BEFORE DELETE ON ledger
                    BEGIN
                        SELECT RAISE(ABORT, 'ledger is append-only');
                    END;
                    """
                )
            )


def set_rls_context(session: Session, *, user_id: str, role: str, purpose: str = "", action: str = "") -> None:
    """Bind per-transaction PostgreSQL session variables consumed by RLS policies
    and switch to non-superuser role `consentmesh_app` so superuser bypass cannot occur.
    On SQLite, deterministic Python checks enforce the identical policy predicate.
    """
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.execute(text("SET LOCAL ROLE consentmesh_app"))
        session.execute(
            text(
                "SELECT set_config('app.user_id', :uid, true), "
                "set_config('app.role', :role, true), "
                "set_config('app.purpose', :purpose, true), "
                "set_config('app.action', :action, true)"
            ),
            {"uid": user_id, "role": role, "purpose": purpose, "action": action},
        )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False, future=True)
