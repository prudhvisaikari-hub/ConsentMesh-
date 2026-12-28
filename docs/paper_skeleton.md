# ConsentMesh: Enforced Consent and Traceable Multi-Agent Provenance for Sensitive Qualitative Analysis

> **Draft skeleton only.** Never invent participants, interviews, citations, approvals, or empirical results. All placeholder fields are marked **`[PENDING]`**. Every citation in Related Work was opened and verified during Phase 8 drafting.

**Authors:** `[PENDING]`
**Affiliation:** `[PENDING]`
**Ethics Approval:** `[PENDING]` (draft application: `consentmesh/ethics_application_draft.md`)
**Pre-registration Link:** `[PENDING]`

---

## Abstract
`[PENDING]` — Summarize problem (multi-role analysis of sensitive qualitative data with local AI assistance), system (ConsentMesh: deterministic consent + forced PostgreSQL RLS, AES-256-GCM crypto-shredding, content-free hash-chained ledger, narrow local Ollama agents pinned to `qwen2.5:3b`, provenance-linked human review), study design (within-subjects counterbalanced Conditions A/B/C, same base model, 20 items/task with 5 seeded errors), and empirical results (`[PENDING]`).

## 1. Introduction
- Tension between AI-assisted qualitative analysis and participant consent, confidentiality, and community accountability (`[PENDING]` exact research questions from `docs/proposal.md`).
- Summary of contributions:
  1. Deny-by-default consent enforcement in both application code (FastAPI `>=0.121`, `scope="function"` commit-before-response) and forced PostgreSQL Row-Level Security (`SET LOCAL ROLE consentmesh_app`), paired with AES-256-GCM envelope encryption and crypto-shredding revocation.
  2. Content-free, append-only hash-chained ledger serialized via PostgreSQL transaction advisory locks with atomic monotonic head-hash anchors.
  3. Local-only narrow multi-agent pipeline (`intake`, `coding`, `contradiction`, `synthesis` + rule-based `privacy_guardian`) with zero tool/network/shell/export access, random-nonce untrusted-data delimiters, strict JSON schemas, and verbatim span grounding.
  4. Counterbalanced within-subjects evaluation harness (Conditions A/B/C, 60 unique synthetic excerpts & claims, pseudonymous logging, CSV export).

## 2. Related Work
### 2.1 Dynamic Consent and Ongoing Data Governance
Traditional one-off paper consent struggles to track evolving research uses and withdrawal preferences in networked digital research. Kaye et al. (2015) proposed *dynamic consent* as a digital communication framework connecting participants and researchers, enabling granular preferences and evolving consent choices to travel with data alongside encryption and governance controls. ConsentMesh operationalizes enforceable, revocable consent technically at the database and export layers: every read, claim action, and export download re-evaluates `allowed_purposes`, `allowed_roles`, `expires_at`, and `revoked`, and withdrawal triggers crypto-shredding of ciphertext, wrapped DEKs, and prior claim revision texts.

### 2.2 Human-in-the-Loop Qualitative Coding
Recent work has examined using LLMs as collaborative aids rather than autonomous coders during qualitative analysis. Dai, Xiong, and Ku (2023) introduced *LLM-in-the-loop* for thematic analysis, structuring iterative human–LLM discussion loops to draft and refine codebooks while keeping human researchers responsible for interpretation. ConsentMesh builds on this co-coding paradigm by restricting LLMs to a narrow local-only runtime, grounding every proposed claim in an exact verbatim substring of redacted text, and requiring an accountable human decision (`accept`, `edit`, `reject`, or `challenge`) before any claim enters an export batch.

### 2.3 Overreliance and Provenance-Oriented Review Interfaces
Decision-support research shows that users frequently accept incorrect AI suggestions even when standard explanations are shown. Buçinca, Malaya, and Gajos (2021) demonstrated that *cognitive forcing functions*—interface mechanisms that encourage deliberate evaluation rather than heuristic trust—can reduce inappropriate overreliance on erroneous AI recommendations, albeit with a usability/effort trade-off. ConsentMesh's evaluation harness (Conditions A, B, and C) directly probes whether provenance metadata (verbatim span links, model/prompt versions, privacy checks) and multi-agent caution notes shift seeded-error detection, false alarms, and review time (`[PENDING]` empirical results).

### 2.4 Indirect Prompt Injection in LLM-Integrated Systems
Greshake et al. (2023) formalized *indirect prompt injection*, demonstrating that LLM-integrated applications blur the boundary between untrusted data and instructions, enabling embedded text to hijack model behavior, exfiltrate data, or misuse tools. Rather than relying solely on prompt wording, ConsentMesh isolates document text structurally: agents execute locally with zero network, shell, filesystem, or export tools; untrusted inputs pass through a rule-based Privacy Guardian and per-call random-nonce delimiters; outputs undergo Pydantic `extra="forbid"` validation and verbatim span matching; and access control is enforced deterministically outside the LLM.

### 2.5 Tamper-Evident Logs and Structured Provenance
Tamper-evident append-only logs, exemplified in Certificate Transparency Version 2.0 (Laurie, Messeri, & Stradling, 2021, RFC 9162), use cryptographic chaining to detect retroactive modification. W3C's PROV-O ontology (W3C, 2013) defines interoperable provenance links among entities, activities, and agents. ConsentMesh adapts both principles to sensitive qualitative research: a content-free hash-chained ledger records IDs, per-entry random salts, and SHA-256 digests (forbidding raw text/PII keys) with truncation-detecting anchors, while every AI claim records its source span offsets/digest, agent, model version, prompt version, and accountable human.

## 3. Formative Study (Planned / Optional)
- **Participants:** `[PENDING]` (draft ethics template `consentmesh/ethics_application_draft.md` proposes 15–20 adults; none recruited yet).
- **Procedure & Interview Guide:** `[PENDING]`.
- **Findings:** `[PENDING]`.

## 4. Methods: System Design & Verification
### 4.1 Architecture and Access Control
ConsentMesh separates presentation (React + Tailwind SPA served behind Nginx), API enforcement (FastAPI `>=0.121`), persistence (PostgreSQL 16), and local inference (Ollama on an internal container network with no published host port). Four roles (`analyst`, `expert`, `community_reviewer`, `admin`) operate under deny-by-default RBAC mirrored by forced PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY` using non-superuser role `consentmesh_app`). Every request executes under `Depends(get_db, scope="function")` so database commits finalize before HTTP responses return, and denied authentication/authorization events explicitly commit `denied` ledger entries prior to returning `401`/`403`.

### 4.2 Envelope Encryption, Withdrawal, and Content-Free Ledger
Record bodies are encrypted with AES-256-GCM using per-record Data Encryption Keys (DEKs) wrapped by a 32-byte server Key Encryption Key (KEK), with additional authenticated data (AAD) bound to `record_id|subject_id`. On consent withdrawal (`POST /api/records/{id}/revoke`, `admin` only), nonces, ciphertext, wrapped DEK, and salt are overwritten with `NULL`, linked claims transition to `withdrawn` with text/excerpts cleared, and prior `claim_revisions` texts are scrubbed under PostgreSQL RLS migration `0004_rls_revisions_revoke`. All subsequent reads return `403`, and previously approved exports omit withdrawn items via live consent re-verification on download. Ledger appends serialize on PostgreSQL via `pg_advisory_xact_lock(7274819201)`, block `UPDATE`/`DELETE` via DB triggers, reject prohibited raw-content keys, and update an atomic monotonic anchor checkpoint.

### 4.3 Local Multi-Agent Pipeline and Model Selection
A deterministic Python state machine executes `init → privacy_check → intake → coding → contradiction → synthesis → ready_for_review` (or `denied`/`failed`). Field-level allowlists restrict `contradiction` and `synthesis` agents to structured claim summaries (never raw record bodies). Coding claims are dropped unless `source_excerpt` matches a verbatim substring of redacted text. Three local Ollama models fitting a 13.8 GB RAM host (`qwen2.5:1.5b`, `llama3.2:1b`, `qwen2.5:3b`) were benchmarked across 10 synthetic records (6 normal incl. PII + 4 prompt-injection attacks) using `scripts/benchmark_ollama_models.py` (see `docs/model_comparison.md`). **`qwen2.5:3b` (`357c53fb659c`)** was selected and pinned (10/10 pass rate, 90.0% grounding, 53.8% theme recall, 4/4 injections flagged, 0/4 injections echoed, 0 PII leaks, mean latency 14.47 s).

### 4.4 Controlled Evaluation Design
- **Design:** Within-subjects, 3 conditions using the identical pinned local base model (`qwen2.5:3b`):
  - **A**: Single agent, plain suggestion (no provenance or peer note).
  - **B**: Single agent + provenance (agent, model/prompt version, privacy status, inspectable source span offsets & SHA-256 digest).
  - **C**: Multiple narrow agents + provenance (adds multi-agent chain and imperfect caution notes calibrated at 4 true positives + 1 false positive per dataset).
- **Counterbalancing:** 6-sequence balanced orders (`ABC`, `BCA`, `CAB`, `ACB`, `CBA`, `BAC`) paired with rotated corpora (`d1`, `d2`, `d3`).
- **Materials:** 3 equal-difficulty synthetic datasets (`data/synthetic/dataset_d1..d3.json`), each with 20 unique excerpts (7 `access`, 7 `cost`, 6 `trust`), 20 unique plausible suggested claims (`prompt_version: coding-v1.2`), and exactly 5 balanced seeded theme errors (`2/2/1` rotated).
- **Logging & Privacy:** Pseudonymous participant codes validated against emails/spaces/names; ground truth and `seeded_error` flags stripped from all participant payloads and decision responses; CSV export neutralizes formula prefixes.
- **Participants & Sample Size:** `[PENDING]` (target `N` awaiting `docs/execution_pack.md`).
- **Statistical Analysis Plan:** `[PENDING]` exact pre-registration confirmation. Placeholder scripts (`analysis/run_mixed_models.py`, `analysis/pre_registered_models.R`) fit random-intercept logistic GLMMs (`correct_detection`, `false_alarm`) and a random-intercept LMM (`log_rt_ms`) with Holm-Bonferroni pairwise contrasts, verified strictly on watermarked `SIMULATED` data.

## 5. Results
> **NO EMPIRICAL DATA COLLECTED YET.** Do not paste simulated analysis outputs here.

- **Seeded-error detection (A vs B vs C):** `[PENDING]`
- **False-alarm rate (A vs B vs C):** `[PENDING]`
- **Review time (`log_rt_ms`):** `[PENDING]`
- **Qualitative participant feedback:** `[PENDING]`

## 6. Technical Verification Summary
- Backend pytest (SQLite + live Uvicorn + mocked/local checks): see latest test run output; 50× live lifecycle, 30× immediate read-after-revoke, and 24-pair live concurrent writes passed.
- Live Docker Compose (`postgres:16-alpine` + migrations `0001`–`0004` + Nginx/React): `demo_lifecycle.py` passed (`valid=True`); 4/4 live PostgreSQL RLS & concurrent ledger tests passed (`4 passed in 1.00s`).
- Live Playwright Chromium verification (`scripts/verify_ui_browser.py`): **18/18 checks passed** across all 4 roles, keyboard navigation, error/empty states, `<5` dashboard suppression, and export omission with **0 console errors and 0 page errors**.
- Unverified items: R reference script (`pre_registered_models.R`) and off-host anchor deployment — detailed plainly in `docs/known_limits.md`.

## 7. Discussion & Limitations
- Overreliance, provenance fatigue, and review-latency trade-offs `[PENDING empirical interpretation]`.
- Technical and operational limits: see `docs/known_limits.md`.

## 8. Conclusion
`[PENDING]`

## References (Verified During Phase 8)
- Buçinca, Z., Malaya, M. B., & Gajos, K. Z. (2021). To Trust or to Think: Cognitive Forcing Functions Can Reduce Overreliance on AI in AI-assisted Decision-making. *Proceedings of the ACM on Human-Computer Interaction*, 5(CSCW1). https://arxiv.org/abs/2102.09692
- Dai, S.-C., Xiong, A., & Ku, L.-W. (2023). LLM-in-the-loop: Leveraging Large Language Model for Thematic Analysis. *Findings of EMNLP 2023*. https://arxiv.org/abs/2310.15100
- Greshake, K., Abdelnabi, S., Mishra, S., Endres, C., Holz, T., & Fritz, M. (2023). Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection. *AISec @ CCS 2023*. https://arxiv.org/abs/2302.12173
- Kaye, J., Whitley, E. A., Lund, D., Morrison, M., Teare, H., & Melham, K. (2015). Dynamic consent: a patient interface for twenty-first century research networks. *European Journal of Human Genetics*, 23(2), 141–146. https://doi.org/10.1038/ejhg.2014.71
- Laurie, B., Messeri, E., & Stradling, R. (2021). Certificate Transparency Version 2.0. *IETF RFC 9162*. https://www.rfc-editor.org/rfc/rfc9162
- W3C (2013). *PROV-O: The PROV Ontology*. W3C Recommendation. https://www.w3.org/TR/prov-o/
