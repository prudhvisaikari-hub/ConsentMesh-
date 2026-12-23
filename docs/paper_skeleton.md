# ConsentMesh: Enforced Consent and Traceable Multi-Agent Provenance for Sensitive Qualitative Analysis

> **Draft skeleton only.** Never invent participants, interviews, citations, approvals, or empirical results. All placeholder fields are marked **`[PENDING]`**.

**Authors:** `[PENDING]`
**Affiliation:** `[PENDING]`
**Ethics Approval:** `[PENDING]` (draft application: `consentmesh/ethics_application_draft.md`)
**Pre-registration Link:** `[PENDING]`

---

## Abstract
`[PENDING]` — Summarize problem (multi-role analysis of sensitive qualitative data with local AI assistance), system (ConsentMesh: deterministic consent/RLS, AES-256-GCM crypto-shredding, content-free hash-chained ledger, narrow local Ollama agents, provenance-linked human review), study design (within-subjects counterbalanced Conditions A/B/C, same base model, 20 items/task with 5 seeded errors), and empirical results (`[PENDING]`).

## 1. Introduction
- Research context and tensions between AI-assisted qualitative coding and participant consent / community accountability (`[PENDING]` citations).
- Research questions (`[PENDING]` exact wording from `docs/proposal.md`).
- Summary of contributions:
  1. Architecture enforcing deny-by-default consent in both application code and PostgreSQL Row-Level Security with envelope encryption and crypto-shredding.
  2. Content-free hash-chained audit ledger with truncation-detecting anchors.
  3. Narrow local-only agent pipeline (no network/shell/export tools) with rule-based Privacy Guardian and span-grounded provenance.
  4. Controlled evaluation harness (Conditions A/B/C, counterbalanced, pseudonymous logging).

## 2. Related Work
- Participatory data governance and dynamic consent `[PENDING — add verified citations]`.
- Human-AI qualitative coding and over-reliance / automation bias `[PENDING — add verified citations]`.
- Audit logs, tamper-evident ledgers, and prompt-injection defenses `[PENDING — add verified citations]`.

## 3. Formative Study (Optional / Planned)
- **Participants:** `[PENDING]` (draft protocol proposes 15–20 adults; none recruited yet).
- **Procedure & Interview Guide:** `[PENDING]`.
- **Findings:** `[PENDING]`.

## 4. ConsentMesh System Design
- **Access & Consent Enforcement:** Roles (`analyst`, `expert`, `community_reviewer`, `admin`), purpose/expiry checks, forced PostgreSQL RLS, `admin` least privilege.
- **Encryption & Withdrawal:** AES-256-GCM envelope encryption; crypto-shredding ciphertext/DEK and scrubbing claims & prior revisions on revocation; live consent re-verification on approved exports.
- **Content-Free Hash-Chained Ledger:** Salted SHA-256 digests, forbidden raw-content keys, append-only DB triggers, head-hash anchors.
- **Local Multi-Agent Pipeline:** Deterministic state-machine controller; `intake`, `coding`, `contradiction`, `synthesis` on local Ollama; rule-based `privacy_guardian`; random-nonce untrusted-data delimiters; Pydantic `extra="forbid"` schemas; verbatim span grounding.
- **Interface & Aggregate Protection:** Review screen (accept/edit/reject, evidence spans, disagreement links, challenge, revision history, keyboard navigation) and dashboard with `k < 5` primary + complementary suppression.

## 5. Controlled Evaluation Design
- **Design:** Within-subjects, 3 conditions using identical local base model (`[PENDING]` model tag):
  - **A**: Single agent, plain suggestion.
  - **B**: Single agent + provenance (model/prompt version, verbatim span highlight, SHA-256 digest, privacy status).
  - **C**: Multiple narrow agents + provenance (adds peer contradiction/synthesis notes).
- **Counterbalancing:** 6-sequence balanced orders (`ABC`, `BCA`, `CAB`, `ACB`, `CBA`, `BAC`) with rotated synthetic corpora (`d1`/`d2`/`d3`).
- **Materials:** 3 unique synthetic datasets × 20 excerpts each, 5 seeded theme errors per dataset.
- **Participants & Sample Size:** `[PENDING]` (target `N` awaiting `docs/execution_pack.md`).
- **Measures & Pre-Registered Models:** `[PENDING]` (placeholder scripts in `analysis/` tested strictly on `SIMULATED` data).

## 6. Results
> **NO EMPIRICAL DATA COLLECTED YET.** Do not paste simulated analysis outputs here.

- **Seeded-error detection (A vs B vs C):** `[PENDING]`
- **False-alarm rate (A vs B vs C):** `[PENDING]`
- **Review time (`log_rt_ms`):** `[PENDING]`
- **Qualitative participant feedback:** `[PENDING]`

## 7. Security & Robustness Verification
- Report verified automated tests (deny cases, crypto-shredding, ledger tamper/truncation, prompt-injection defense, `k < 5` suppression).
- Plainly note unverified checks prior to live run (PostgreSQL RLS via Docker, live Ollama model run, manual browser check — see `docs/known_limits.md`).

## 8. Discussion & Limitations
- Over-reliance, provenance fatigue, and review latency trade-offs `[PENDING empirical interpretation]`.
- Technical limits: see `docs/known_limits.md`.

## 9. Conclusion
`[PENDING]`

## References
`[PENDING — insert verified BibTeX entries only]`
