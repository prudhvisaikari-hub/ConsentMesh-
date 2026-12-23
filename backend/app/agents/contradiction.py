"""Contradiction agent: sees ONLY structured claim summaries, never raw record bodies."""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.ollama_client import LocalLLMClient
from app.agents.privacy_guardian import inspect_and_redact
from app.agents.prompts import CONTRADICTION_SYSTEM_PROMPT, PROMPT_VERSIONS
from app.security.rbac import require_agent_field


class ContradictionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_a_id: int
    claim_b_id: int
    rationale: str = Field(min_length=1, max_length=300)


class ContradictionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contradictions: list[ContradictionItem] = Field(default_factory=list, max_length=20)


def run_contradiction_agent(
    llm: LocalLLMClient, claims: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    """Accepts claim dicts containing ONLY {id, theme, claim_text}. Returns (valid_pairs, dropped)."""
    require_agent_field("contradiction", "claim")
    if len(claims) < 2:
        return [], 0

    minimal_claims = [
        {"id": int(c["id"]), "theme": str(c["theme"]), "claim_text": str(c["claim_text"])}
        for c in claims
    ]
    valid_ids = {c["id"] for c in minimal_claims}

    raw = llm.generate_json(
        system_prompt=CONTRADICTION_SYSTEM_PROMPT,
        data_payload=json.dumps({"claims": minimal_claims}, ensure_ascii=True),
    )
    try:
        parsed = ContradictionOutput.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Contradiction agent produced invalid schema: {exc}") from exc

    verified: list[dict[str, Any]] = []
    dropped = 0
    for item in parsed.contradictions:
        if (
            item.claim_a_id == item.claim_b_id
            or item.claim_a_id not in valid_ids
            or item.claim_b_id not in valid_ids
        ):
            dropped += 1
            continue
        verified.append(
            {
                "claim_a_id": item.claim_a_id,
                "claim_b_id": item.claim_b_id,
                "rationale": inspect_and_redact(item.rationale).sanitized_text,
                "agent": "contradiction",
                "model_version": llm.model_version,
                "prompt_version": PROMPT_VERSIONS["contradiction"],
            }
        )
    return verified, dropped
