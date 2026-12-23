"""Intake agent: structural metadata extraction on privacy-redacted text only."""
from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.ollama_client import LocalLLMClient
from app.agents.privacy_guardian import inspect_and_redact
from app.agents.prompts import INTAKE_SYSTEM_PROMPT, PROMPT_VERSIONS
from app.security.rbac import require_agent_field


class IntakeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_guess: str = Field(min_length=1, max_length=16)
    suggested_topics: list[str] = Field(default_factory=list, max_length=10)
    notes: str = Field(default="", max_length=400)


def run_intake_agent(llm: LocalLLMClient, sanitized_text: str) -> dict[str, Any]:
    require_agent_field("intake", "text")
    raw = llm.generate_json(system_prompt=INTAKE_SYSTEM_PROMPT, data_payload=sanitized_text)
    try:
        parsed = IntakeOutput.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Intake agent produced invalid schema: {exc}") from exc

    # Scrub any PII accidentally emitted in free-text notes.
    scrubbed_notes = inspect_and_redact(parsed.notes).sanitized_text
    sentence_count = max(1, len([s for s in re.split(r"(?<=[.!?])\s+", sanitized_text.strip()) if s]))
    return {
        "agent": "intake",
        "model_version": llm.model_version,
        "prompt_version": PROMPT_VERSIONS["intake"],
        "sentence_count": sentence_count,
        "language_guess": parsed.language_guess,
        "suggested_topics": [inspect_and_redact(t).sanitized_text[:48] for t in parsed.suggested_topics],
        "notes": scrubbed_notes,
    }
