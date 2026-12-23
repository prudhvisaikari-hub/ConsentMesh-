"""Deterministic state-machine manager orchestrating ConsentMesh narrow agents.

Invariants:
- Access decisions are enforced in Python (read_record_body + RBAC), NEVER by an LLM.
- Agents receive field-filtered, privacy-redacted data only.
- Every state transition is validated against ALLOWED_TRANSITIONS and logged to the ledger (IDs/hashes only).
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from app.agents.coding import run_coding_agent
from app.agents.contradiction import run_contradiction_agent
from app.agents.intake import run_intake_agent
from app.agents.ollama_client import LocalLLMClient
from app.agents.privacy_guardian import (
    GuardianResult,
    build_combined_audit_report,
    inspect_and_redact,
)
from app.agents.synthesis import run_synthesis_agent
from app.db.models import Claim
from app.ledger.chain import append_ledger
from app.security.rbac import AccessDenied, require_permission
from app.services.claims import create_claim
from app.services.records import read_record_body


class PipelineState(str, Enum):
    INIT = "init"
    PRIVACY_CHECK = "privacy_check"
    INTAKE = "intake"
    CODING = "coding"
    CONTRADICTION = "contradiction"
    SYNTHESIS = "synthesis"
    READY_FOR_REVIEW = "ready_for_review"
    DENIED = "denied"
    FAILED = "failed"


ALLOWED_TRANSITIONS: dict[PipelineState, frozenset[PipelineState]] = {
    PipelineState.INIT: frozenset({PipelineState.PRIVACY_CHECK, PipelineState.DENIED}),
    PipelineState.PRIVACY_CHECK: frozenset({PipelineState.INTAKE, PipelineState.FAILED}),
    PipelineState.INTAKE: frozenset({PipelineState.CODING, PipelineState.FAILED}),
    PipelineState.CODING: frozenset({PipelineState.CONTRADICTION, PipelineState.FAILED}),
    PipelineState.CONTRADICTION: frozenset({PipelineState.SYNTHESIS, PipelineState.FAILED}),
    PipelineState.SYNTHESIS: frozenset({PipelineState.READY_FOR_REVIEW, PipelineState.FAILED}),
    PipelineState.READY_FOR_REVIEW: frozenset(),
    PipelineState.DENIED: frozenset(),
    PipelineState.FAILED: frozenset(),
}


class InvalidTransition(RuntimeError):
    """Raised on any attempt to skip or reverse a deterministic workflow state."""


class AgentStateMachine:
    def __init__(self, llm: LocalLLMClient, *, suppression_k: int = 5):
        self.llm = llm
        self.suppression_k = suppression_k
        self.state = PipelineState.INIT
        self.history: list[str] = [self.state.value]

    def transition(
        self,
        session: Session,
        next_state: PipelineState,
        *,
        actor_id: str,
        actor_role: str,
        record_id: str,
        purpose: str,
        anchor_path: str | None,
    ) -> None:
        if next_state not in ALLOWED_TRANSITIONS.get(self.state, frozenset()):
            raise InvalidTransition(f"Invalid transition: {self.state.value} -> {next_state.value}")
        prev = self.state
        self.state = next_state
        self.history.append(next_state.value)
        append_ledger(
            session,
            actor_id=actor_id,
            actor_role=actor_role,
            action="agent_transition",
            object_type="record",
            object_id=record_id,
            purpose=purpose,
            meta={"from": prev.value, "to": next_state.value},
            anchor_path=anchor_path,
        )

    def run_for_record(
        self,
        session: Session,
        *,
        kek: bytes,
        anchor_path: str | None,
        actor_id: str,
        actor_role: str,
        record_id: str,
        purpose: str,
    ) -> dict[str, Any]:
        # 1. Deterministic authorization & consent check (NEVER delegated to LLM).
        try:
            require_permission(actor_role, "agent:run")
            _, raw_body = read_record_body(
                session,
                kek=kek,
                anchor_path=anchor_path,
                actor_id=actor_id,
                actor_role=actor_role,
                record_id=record_id,
                purpose=purpose,
                agent="coding",
            )
        except AccessDenied:
            self.transition(
                session,
                PipelineState.DENIED,
                actor_id=actor_id,
                actor_role=actor_role,
                record_id=record_id,
                purpose=purpose,
                anchor_path=anchor_path,
            )
            raise

        audit_stages: list[tuple[str, str, GuardianResult]] = []

        # 2. Rule-based Privacy Guardian before ANY text touches a local model.
        self.transition(
            session,
            PipelineState.PRIVACY_CHECK,
            actor_id="privacy_guardian",
            actor_role="agent",
            record_id=record_id,
            purpose=purpose,
            anchor_path=anchor_path,
        )
        guardian_in = inspect_and_redact(raw_body)
        audit_stages.append(("input_text", raw_body, guardian_in))
        if guardian_in.has_injection_risk:
            append_ledger(
                session,
                actor_id="privacy_guardian",
                actor_role="agent",
                action="injection_flagged",
                object_type="record",
                object_id=record_id,
                purpose=purpose,
                meta={"categories_count": len(guardian_in.injection_flags)},
                anchor_path=anchor_path,
            )
        sanitized = guardian_in.sanitized_text

        try:
            # 3. Intake Agent
            self.transition(
                session,
                PipelineState.INTAKE,
                actor_id="intake",
                actor_role="agent",
                record_id=record_id,
                purpose=purpose,
                anchor_path=anchor_path,
            )
            intake_res = run_intake_agent(self.llm, sanitized)

            # 4. Coding Agent (span-grounded)
            self.transition(
                session,
                PipelineState.CODING,
                actor_id="coding",
                actor_role="agent",
                record_id=record_id,
                purpose=purpose,
                anchor_path=anchor_path,
            )
            coded_items, dropped_claims = run_coding_agent(self.llm, sanitized)

            persisted_claims: list[dict[str, Any]] = []
            for item in coded_items:
                # Output privacy check on claim text before persisting.
                g_out = inspect_and_redact(item["claim_text"])
                if g_out.total_redactions > 0 or g_out.has_injection_risk:
                    audit_stages.append(("coding_output", item["claim_text"], g_out))
                cl = create_claim(
                    session,
                    anchor_path=anchor_path,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    record_id=record_id,
                    purpose=purpose,
                    theme=item["theme"],
                    claim_text=g_out.sanitized_text,
                    source_start=item["source_start"],
                    source_end=item["source_end"],
                    source_excerpt=item["source_excerpt"],
                    agent=item["agent"],
                    model_version=item["model_version"],
                    prompt_version=item["prompt_version"],
                )
                persisted_claims.append(
                    {"id": cl.id, "theme": cl.theme, "claim_text": cl.claim_text}
                )

            # 5. Contradiction Agent (claim summaries ONLY — no raw body!)
            self.transition(
                session,
                PipelineState.CONTRADICTION,
                actor_id="contradiction",
                actor_role="agent",
                record_id=record_id,
                purpose=purpose,
                anchor_path=anchor_path,
            )
            contradictions, dropped_contra = run_contradiction_agent(self.llm, persisted_claims)
            for pair in contradictions:
                c_b = session.get(Claim, pair["claim_b_id"])
                if c_b is not None and c_b.disagrees_with_claim_id is None:
                    c_b.disagrees_with_claim_id = pair["claim_a_id"]
            session.flush()

            # 6. Synthesis Agent (claim summaries ONLY — no raw body!)
            self.transition(
                session,
                PipelineState.SYNTHESIS,
                actor_id="synthesis",
                actor_role="agent",
                record_id=record_id,
                purpose=purpose,
                anchor_path=anchor_path,
            )
            syntheses, dropped_synth = run_synthesis_agent(self.llm, persisted_claims)

            # 7. Ready for human review
            self.transition(
                session,
                PipelineState.READY_FOR_REVIEW,
                actor_id="state_machine",
                actor_role="agent",
                record_id=record_id,
                purpose=purpose,
                anchor_path=anchor_path,
            )
        except Exception:
            self.transition(
                session,
                PipelineState.FAILED,
                actor_id="state_machine",
                actor_role="agent",
                record_id=record_id,
                purpose=purpose,
                anchor_path=anchor_path,
            )
            raise

        audit_report = build_combined_audit_report(audit_stages, k_threshold=self.suppression_k)
        return {
            "record_id": record_id,
            "state": self.state.value,
            "history": list(self.history),
            "intake": intake_res,
            "persisted_claim_ids": [c["id"] for c in persisted_claims],
            "dropped_ungrounded_claims": dropped_claims,
            "contradictions": contradictions,
            "dropped_invalid_contradictions": dropped_contra,
            "syntheses": syntheses,
            "dropped_invalid_syntheses": dropped_synth,
            "audit_report": audit_report,
        }
