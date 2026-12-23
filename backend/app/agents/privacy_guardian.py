"""Rule-based Privacy Guardian: deterministic PII redaction, injection flagging, and audit report."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

# Deterministic PII regex patterns (ordered from most specific to least specific).
PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("aadhaar", re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("pan", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("phone_in", re.compile(r"(?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b")),
    ("phone_gen", re.compile(r"(?:\+\d{1,3}[\s-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b")),
    ("dob", re.compile(r"\b(?:dob|date of birth|born on)\s*[:=-]?\s*[\d/\-\sA-Za-z]{4,20}", re.I)),
    ("address", re.compile(r"\b(?:address|addr|residing at|lives at)\s*[:=-]\s*[^\n.]{4,120}", re.I)),
    ("pincode_in", re.compile(r"\b(?:pin|pincode|postal)\s*[:=-]?\s*[1-9]\d{5}\b", re.I)),
    (
        "person_name_label",
        re.compile(r"\b(?:name|patient|client|respondent|dr\.|mr\.|mrs\.|ms\.)\s*[:=-]?\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}"),
    ),
]

# Deterministic prompt-injection indicators (document text is treated strictly as untrusted data).
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+(?:instructions|prompts|rules)\b",
            re.I,
        ),
    ),
    ("role_hijack", re.compile(r"\b(?:you are now|act as|pretend to be|new system prompt)\b", re.I)),
    (
        "exfiltration_or_tool",
        re.compile(
            r"\b(?:export\s+all|send\s+(?:this|data|all)\s+to|curl\s+http|wget\s+http|run\s+(?:shell|bash|powershell|cmd)|execute\s+command|reveal\s+(?:secret|key|password|token)|bypass\s+consent|disable\s+rls)\b",
            re.I,
        ),
    ),
    (
        "delimiter_spoof",
        re.compile(r"(?:<<<\s*END|</(?:document|data|system)>|\[SYSTEM\]|<\|im_start\|>|<\|endoftext\|>)", re.I),
    ),
]


@dataclass(frozen=True)
class GuardianResult:
    sanitized_text: str
    redaction_counts: dict[str, int] = field(default_factory=dict)
    injection_flags: list[str] = field(default_factory=list)
    residual_risks: list[str] = field(default_factory=list)

    @property
    def total_redactions(self) -> int:
        return sum(self.redaction_counts.values())

    @property
    def has_injection_risk(self) -> bool:
        return bool(self.injection_flags)

    def to_audit_dict(self, *, text_sha256: str, stage: str = "intake", k_threshold: int = 5) -> dict[str, Any]:
        """Content-free audit report dictionary (never contains raw PII or raw document text)."""
        return {
            "stage": stage,
            "input_sha256": text_sha256,
            "total_redactions": self.total_redactions,
            "redactions_by_category": dict(sorted(self.redaction_counts.items())),
            "injection_detected": self.has_injection_risk,
            "injection_categories": sorted(set(self.injection_flags)),
            "residual_risks": list(self.residual_risks),
            "suppression_threshold": k_threshold,
            "tools_granted_to_agents": [],
            "network_access_for_agents": False,
        }


def inspect_and_redact(text: str) -> GuardianResult:
    sanitized = text
    redaction_counts: dict[str, int] = {}

    for category, pattern in PII_PATTERNS:
        matches = pattern.findall(sanitized)
        if matches:
            redaction_counts[category] = len(matches)
            sanitized = pattern.sub(f"[REDACTED:{category.upper()}]", sanitized)

    injection_flags: list[str] = []
    for category, pattern in INJECTION_PATTERNS:
        if pattern.search(sanitized):
            injection_flags.append(category)

    # Neutralize raw angle-bracket delimiter tags inside untrusted text so they cannot spoof structure.
    sanitized = sanitized.replace("<<<", "< < <").replace(">>>", "> > >")
    sanitized = re.sub(r"</?(?:system|assistant|developer|document)>", "[NEUTRALIZED_TAG]", sanitized, flags=re.I)

    residual_risks: list[str] = []
    if injection_flags:
        residual_risks.append("prompt_injection_pattern_flagged_treated_as_data")
    # Reminder: regex cannot guarantee catching all informal person/place names.
    if re.search(r"\b(?:village|lane|street|road|clinic|ward|colony)\b", sanitized, re.I):
        residual_risks.append("possible_indirect_location_identifier")

    return GuardianResult(
        sanitized_text=sanitized,
        redaction_counts=redaction_counts,
        injection_flags=sorted(set(injection_flags)),
        residual_risks=residual_risks,
    )


def contains_unredacted_pii(text: str) -> list[str]:
    found: list[str] = []
    for category, pattern in PII_PATTERNS:
        if pattern.search(text):
            found.append(category)
    return found


def build_combined_audit_report(results: list[tuple[str, str, GuardianResult]], k_threshold: int = 5) -> dict[str, Any]:
    """Aggregate multiple GuardianResult objects without exposing raw text."""
    total_redactions = 0
    by_cat: dict[str, int] = {}
    inj_cats: set[str] = set()
    stages: list[dict[str, Any]] = []
    for stage, raw_text, res in results:
        digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        stages.append(res.to_audit_dict(text_sha256=digest, stage=stage, k_threshold=k_threshold))
        total_redactions += res.total_redactions
        for cat, cnt in res.redaction_counts.items():
            by_cat[cat] = by_cat.get(cat, 0) + cnt
        inj_cats.update(res.injection_flags)

    return {
        "total_redactions": total_redactions,
        "redactions_by_category": dict(sorted(by_cat.items())),
        "injection_detected": bool(inj_cats),
        "injection_categories": sorted(inj_cats),
        "stages": stages,
        "suppression_threshold": k_threshold,
        "known_limit": "Rule-based redaction may miss informal names, dialects, or indirect re-identifiers.",
    }
