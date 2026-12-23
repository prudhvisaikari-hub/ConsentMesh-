"""Container entrypoint: apply Alembic migrations, optionally seed synthetic dev users, start API."""
from __future__ import annotations

import os
import subprocess
import sys

from app.config import get_settings
from app.db.seed import seed_synthetic_users
from app.db.session import build_engine, make_session_factory


def main() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    if os.getenv("CONSENTMESH_AUTO_SEED", "false").lower() == "true":
        cfg = get_settings()
        if cfg.env == "production":
            print("Refusing CONSENTMESH_AUTO_SEED=true in production.", file=sys.stderr)
        else:
            factory = make_session_factory(build_engine(cfg.database_url))
            with factory() as s:
                created = seed_synthetic_users(s)
                s.commit()
                if created:
                    print(f"Seeded synthetic dev accounts: {', '.join(created)}")
    os.execvp(
        "uvicorn",
        ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"],
    )


if __name__ == "__main__":
    main()
