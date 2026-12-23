"""Deterministic deny-by-default RBAC and agent field allowlists."""
from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    ANALYST = "analyst"
    EXPERT = "expert"
    COMMUNITY_REVIEWER = "community_reviewer"
    ADMIN = "admin"


ALL_ROLES = frozenset(r.value for r in Role)

# Action-level authorization matrix (deny by default: unlisted action or role => DENIED).
PERMISSIONS: dict[str, frozenset[str]] = {
    "record:ingest": frozenset({Role.ANALYST.value}),
    "record:list_meta": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value, Role.ADMIN.value}),
    # Raw record body read ALSO requires record.allowed_roles + record.allowed_purposes + unrevoked + unexpired!
    "record:read_body": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value, Role.ADMIN.value}),
    "record:revoke": frozenset({Role.ADMIN.value}),
    "claim:list": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value}),
    "claim:propose": frozenset({Role.ANALYST.value}),
    "claim:decide": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value}),
    "claim:edit": frozenset({Role.ANALYST.value, Role.EXPERT.value}),
    "claim:challenge": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value}),
    "claim:revisions": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value, Role.ADMIN.value}),
    "export:request": frozenset({Role.ANALYST.value}),
    "export:approve": frozenset({Role.EXPERT.value, Role.ADMIN.value}),
    "export:download": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.ADMIN.value}),
    "dashboard:view": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value, Role.ADMIN.value}),
    "ledger:verify": frozenset({Role.EXPERT.value, Role.ADMIN.value}),
    "ledger:view": frozenset({Role.ADMIN.value, Role.EXPERT.value}),
    "user:manage": frozenset({Role.ADMIN.value}),
    "agent:run": frozenset({Role.ANALYST.value}),
    "study:access": frozenset({Role.ANALYST.value, Role.EXPERT.value, Role.COMMUNITY_REVIEWER.value, Role.ADMIN.value}),
}

# Field-level allowlist enforced before any agent receives data (preserved & extended from prototype).
AGENT_FIELD_ALLOW: dict[str, frozenset[str]] = {
    "intake": frozenset({"text", "metadata"}),
    "coding": frozenset({"text"}),
    "contradiction": frozenset({"claim"}),
    "synthesis": frozenset({"claim"}),
    "privacy_guardian": frozenset({"text", "claim"}),
}


class AccessDenied(Exception):
    """Deterministic access denial."""

    def __init__(self, reason: str = "access denied"):
        super().__init__(reason)
        self.reason = reason


def require_permission(role: str, action: str) -> None:
    allowed = PERMISSIONS.get(action, frozenset())
    if role not in allowed:
        raise AccessDenied(f"role '{role}' denied for action '{action}'")


def require_agent_field(agent: str, field: str) -> None:
    if field not in AGENT_FIELD_ALLOW.get(agent, frozenset()):
        raise AccessDenied(f"agent '{agent}' denied field '{field}'")
