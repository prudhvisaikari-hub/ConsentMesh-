"""FastAPI dependency helpers for database sessions, authentication, and CSRF."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Generator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import User
from app.db.session import SQLITE_TX_LOCK
from app.security.auth import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    decode_access_token,
)


@dataclass(frozen=True)
class CurrentUser:
    id: str
    username: str
    role: str
    auth_mode: str  # "cookie" | "bearer"


def get_db(request: Request) -> Generator[Session, None, None]:
    factory = request.app.state.session_factory
    is_sqlite = request.app.state.engine.dialect.name == "sqlite"
    if is_sqlite:
        SQLITE_TX_LOCK.acquire()
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        if is_sqlite:
            SQLITE_TX_LOCK.release()


def get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", get_settings())


def get_current_user(
    request: Request,
    db: Session = Depends(get_db, scope="function"),
    settings: Settings = Depends(get_app_settings),
) -> CurrentUser:
    auth_header = request.headers.get("Authorization", "")
    token: str | None = None
    auth_mode = "cookie"
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        auth_mode = "bearer"
    else:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        auth_mode = "cookie"

    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")

    try:
        payload = decode_access_token(settings.jwt_secret, token)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.") from exc

    if auth_mode == "cookie" and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        csrf_hdr = request.headers.get(CSRF_HEADER_NAME, "")
        csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
        if not csrf_hdr or csrf_hdr != payload.get("csrf") or csrf_hdr != csrf_cookie:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token check failed.")

    user = db.get(User, payload.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive or not found.")

    return CurrentUser(id=user.id, username=user.username, role=user.role, auth_mode=auth_mode)
