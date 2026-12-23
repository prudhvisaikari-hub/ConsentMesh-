"""Dev-only synthetic user seeder (never runs automatically in production)."""
from __future__ import annotations

import secrets
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import User
from app.security.auth import hash_password

SYNTHETIC_ACCOUNTS = [
    ("analyst", "analyst"),
    ("expert", "expert"),
    ("reviewer", "community_reviewer"),
    ("admin", "admin"),
]


def seed_synthetic_users(session: Session, password: str = "synthetic-pass-123") -> list[str]:
    created: list[str] = []
    for username, role in SYNTHETIC_ACCOUNTS:
        existing = session.execute(select(User).where(User.username == username)).scalar_one_or_none()
        if existing is None:
            session.add(
                User(
                    id=f"u-{role}-{secrets.token_hex(3)}",
                    username=username,
                    role=role,
                    password_hash=hash_password(password),
                    is_active=True,
                )
            )
            created.append(username)
    session.flush()
    return created
