# ConsentMesh Data Management Plan (Synthetic-Only Phase)

> **Ethics Approval:** `[PENDING]` — draft template exists at [ethics_application_draft.md](file:///c:/Users/prudh/Downloads/consentmesh/consentmesh/ethics_application_draft.md).
> **Data Policy:** This workspace is configured exclusively for **synthetic data**. Real personal data must not be uploaded or stored.

## 1. Data Categories
- **Synthetic source records (`records`)**: invented qualitative excerpts encrypted at rest (`AES-256-GCM`), tagged `is_synthetic = true`. Non-synthetic uploads are deterministically rejected (`403`).
- **Claims & revisions (`claims`, `claim_revisions`, `claim_challenges`)**: theme labels, concise summaries, verbatim redacted spans, full provenance (`agent`, `model_version`, `prompt_version`, `accountable_human`).
- **Ledger (`ledger`, `ledger_anchors`)**: pseudonymous actor IDs, roles, actions, object IDs, per-entry random salts, and SHA-256 digests — **never raw text or PII**. Denied actions (`login_denied`, unauthorized `read`/`propose`/`decide`/`export`) are committed prior to returning `401`/`403`.
- **Study mode corpora (`data/synthetic/dataset_d1..d3.json`)**: 60 unique, realistic synthetic excerpts and 60 unique suggested claims (5 balanced seeded errors per dataset, `prompt_version: coding-v1.2`, zero boilerplate templates, zero personal data).
- **Study mode events (`study_sessions`, `study_events`)**: pseudonymous participant codes (regex-validated against emails/spaces/names), condition order, decision, reaction time (ms), boolean flags; CSV export neutralizes formula prefixes.
- **Simulated analysis files (`analysis/simulated_*`)**: watermarked `data_origin=SIMULATED` test files only.

## 2. Confidentiality & Local Processing
- All AI processing uses a **local Ollama instance** (`127.0.0.1` / internal Docker `ollama`), pinned to **`qwen2.5:3b`** (`357c53fb659c`). No hosted LLM APIs exist in the application code.
- Rule-based `privacy_guardian.py` redacts common direct identifiers before any text reaches the local model and scrubs model outputs before persistence.

## 3. Consent, Retention & Withdrawal
- Each record specifies explicit `allowed_purposes`, `allowed_roles`, and `expires_at` (default 365 days).
- Expired records are automatically denied on read (application + PostgreSQL RLS) and excluded from exports.
- Withdrawing consent (`POST /api/records/{id}/revoke`, `admin` only) commits before HTTP response (`scope="function"`), **crypto-shreds** `body_nonce`, `body_ciphertext`, `dek_nonce`, `wrapped_dek`, and `salt`, marks linked claims `withdrawn`, scrubs claim and prior revision texts (enforced via PostgreSQL RLS migration `0004_rls_revisions_revoke`), and excludes them from all future downloads of previously approved exports.

## 4. Access & Sharing
- Default deny enforced in both FastAPI RBAC and forced PostgreSQL RLS (`SET LOCAL ROLE consentmesh_app`).
- Export batches require dual control (`analyst` requests; `expert` or `admin` approves; self-approval blocked).
- Dashboard aggregates suppress counts below `5` with complementary suppression.

## 5. Backups & Long-Term Storage
- Development backups/retention periods for any future real study: **`[PENDING]`** (to be finalized with institutional ethics committee).
- If encrypted DB backups exist in a future real deployment, withdrawing consent requires destroying backup copies or rotating/destroying corresponding key material per institutional policy (`[PENDING]`).
