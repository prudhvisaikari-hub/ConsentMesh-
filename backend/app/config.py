"""Application configuration with local-only enforcement and safe defaults."""
from __future__ import annotations

import base64
import ipaddress
import os
import secrets
from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_OLLAMA_HOSTS = {"127.0.0.1", "localhost", "::1", "ollama", "host.docker.internal"}


def _is_local_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if host in ALLOWED_OLLAMA_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback
    except ValueError:
        return False


def _default_dev_kek() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONSENTMESH_", env_file=".env", extra="ignore")

    env: str = "development"  # development | test | production
    database_url: str = "sqlite:///./consentmesh_dev.db"
    jwt_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    kek_b64: str = Field(default_factory=_default_dev_kek)
    jwt_expire_minutes: int = 120
    cookie_secure: bool = False
    ledger_anchor_path: str = "./ledger_anchor.json"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    suppression_k: int = 5
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @field_validator("ollama_base_url")
    @classmethod
    def enforce_local_ollama(cls, v: str) -> str:
        if not _is_local_url(v):
            raise ValueError(
                f"Non-local Ollama URL rejected ({v!r}). Raw text must never leave this machine."
            )
        return v.rstrip("/")

    @field_validator("suppression_k")
    @classmethod
    def enforce_min_k(cls, v: int) -> int:
        if v < 5:
            raise ValueError("suppression_k must be at least 5.")
        return v

    def kek_bytes(self) -> bytes:
        raw = base64.urlsafe_b64decode(self.kek_b64.encode("ascii"))
        if len(raw) != 32:
            raise ValueError("CONSENTMESH_KEK_B64 must decode to exactly 32 bytes (AES-256).")
        return raw

    def validate_production(self) -> None:
        if self.env == "production":
            if "CONSENTMESH_JWT_SECRET" not in os.environ:
                raise RuntimeError("CONSENTMESH_JWT_SECRET must be set in production.")
            if "CONSENTMESH_KEK_B64" not in os.environ:
                raise RuntimeError("CONSENTMESH_KEK_B64 must be set in production.")
            if not self.database_url.startswith("postgresql"):
                raise RuntimeError("Production must use PostgreSQL with RLS enabled.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_production()
    return settings
