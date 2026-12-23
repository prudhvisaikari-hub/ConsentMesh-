"""Synthesis agent: sees ONLY structured claim summaries, never raw record bodies."""
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.ollama_client import LocalLLMClient
from app.agents.privacy_guardian import inspect_and_redact
from app.agents.prompts import PROMPT_VERSIONS, SYNTHESIS_SYSTEM_PROMPT
from app.security.rbac import require_agent_field

AllowedTheme = Literal["access", "cost", "trust", "other"]


class SynthesisItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: AllowedTheme
    summary: str = Field(min_length=1, max_length=400)
    supporting_claim_ids: list[int] = Field(min_length=1, max_length=30)


class SynthesisOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    syntheses: list[SynthesisItem] = Field(default_factory=list, max_length=10)


def run_synthesis_agent(
    llm: LocalLLMClient, claims: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    """Accepts claim dicts containing ONLY {id, theme, claim_text}. Returns (valid_syntheses, dropped)."""
    require_agent_field("synthesis", "claim")
    if not claims:
        return [], 0

    minimal_claims = [
        {"id": int(c["id"]), "theme": str(c["theme"]), "claim_text": str(c["claim_text"])}
        for c in claims
    ]
    valid_ids = {c["id"] for c in minimal_claims}

    raw = llm.generate_json(
        system_prompt=SYNTHESIS_SYSTEM_PROMPT,
        data_payload=json.dumps({"claims": minimal_claims}, ensure_ascii=True),
    )
    try:
        parsed = SynthesisOutput.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Synthesis agent produced invalid schema: {exc}") from exc

    verified: list[dict[str, Any]] = []
    dropped = 0
    for item in parsed.syntheses:
        good_ids = [cid for cid in item.supporting_claim_ids if cid in valid_ids]
        if not good_ids:
            dropped += 1
            continue
        verified.append(
            {
                "theme": item.theme,
                "summary": inspect_and_redact(item.summary).sanitized_text,
                "supporting_claim_ids": sorted(set(good_ids)),
                "agent": "synthesis",
                "model_version": llm.model_version,
                "prompt_version": PROMPT_VERSIONS["synthesis"],
            }
        )
    return verified, dropped
