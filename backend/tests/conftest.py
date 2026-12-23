from __future__ import annotations

import base64
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.seed import seed_synthetic_users
from app.main import create_app


@pytest.fixture()
def test_env(tmp_path: Path):
    db_path = tmp_path / "test_cm.db"
    anchor_path = tmp_path / "anchor.json"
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

    client = TestClient(app)

    def login_bearer(username: str, password: str = "synthetic-pass-123") -> dict[str, str]:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        assert r.status_code == 200, r.text
        token = r.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return {
        "app": app,
        "client": client,
        "settings": settings,
        "anchor_path": anchor_path,
        "login": login_bearer,
    }
