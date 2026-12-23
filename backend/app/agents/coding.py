"""Span-grounded coding agent: every claim must cite an exact substring of redacted text."""
from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.ollama_client import LocalLLMClient
from app.agents.privacy_guardian import inspect_and_redact
from app.agents.prompts import CODING_SYSTEM_PROMPT, PROMPT_VERSIONS
from app.security.rbac import require_agent_field

AllowedTheme = Literal["access", "cost", "trust", "other"]


class RawClaimItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: AllowedTheme
    claim_text: str = Field(min_length=1, max_length=300)
    source_excerpt: str = Field(min_length=1, max_length=400)


class CodingOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[RawClaimItem] = Field(default_factory=list, max_length=20)


def run_coding_agent(llm: LocalLLMClient, sanitized_text: str) -> tuple[list[dict[str, Any]], int]:
    """Returns (verified_claims, dropped_ungrounded_count)."""
    require_agent_field("coding", "text")
    raw = llm.generate_json(system_prompt=CODING_SYSTEM_PROMPT, data_payload=sanitized_text)
    try:
        parsed = CodingOutput.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Coding agent produced invalid schema: {exc}") from exc

    verified: list[dict[str, Any]] = []
    dropped = 0
    for item in parsed.claims:
        excerpt = item.source_excerpt.strip()
        start = sanitized_text.find(excerpt)
        if start == -1:
            # Drop any claim whose excerpt is not verbatim present in the sanitized source text.
            dropped += 1
            continue
        end = start + len(excerpt)
        scrubbed_claim = inspect_and_redact(item.claim_text).sanitized_text
        span_sha = hashlib.sha256(f"{start}:{end}:{excerpt}".encode("utf-8")).hexdigest()
        verified.append(
            {
                "theme": item.theme,
                "claim_text": scrubbed_claim,
                "source_start": start,
                "source_end": end,
                "source_excerpt": excerpt,
                "source_span_sha256": span_sha,
                "agent": "coding",
                "model_version": llm.model_version,
                "prompt_version": PROMPT_VERSIONS["coding"],
            }
        )
    return verified, dropped
