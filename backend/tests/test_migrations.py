from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.db.models import Base


def test_alembic_upgrade_matches_orm_models(tmp_path: Path):
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "alembic_schema.db"
    env = os.environ.copy()
    env["CONSENTMESH_DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"

    res = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr + res.stdout

    engine = create_engine(env["CONSENTMESH_DATABASE_URL"])
    insp = inspect(engine)
    db_tables = set(insp.get_table_names()) - {"alembic_version"}
    orm_tables = set(Base.metadata.tables.keys())
    assert db_tables == orm_tables, f"Schema drift! DB={db_tables}, ORM={orm_tables}"
    for table_name, table in Base.metadata.tables.items():
        db_cols = {c["name"] for c in insp.get_columns(table_name)}
        orm_cols = {c.name for c in table.columns}
        assert db_cols == orm_cols, f"Column drift in {table_name}: DB={db_cols}, ORM={orm_cols}"
