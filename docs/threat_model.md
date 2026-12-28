# ConsentMesh Threat Model

> Status: Updated after Phase 2 (reliability/concurrency), Phase 3 (live PostgreSQL RLS verification), and Phase 5 (3-model prompt-injection benchmark). Re-review before any deployment beyond synthetic testing.

## 1. Protected Assets
1. **Sensitive qualitative record bodies** (synthetic during development).
2. **Consent parameters** (`allowed_purposes`, `allowed_roles`, `expires_at`, `revoked`).
3. **Per-record Data Encryption Keys (DEKs)** and the server **Key Encryption Key (KEK)**.
4. **Provenance & accountability records** (claim span offsets, model/prompt versions, accountable human).
5. **Audit ledger integrity** (ordering, completeness, concurrency safety, zero raw content leakage).
6. **Small-group privacy** in aggregate dashboards (`k < 5` suppression).

## 2. Trust Boundaries
- **Browser UI ↔ FastAPI API**: untrusted client input; cookie auth requires `HttpOnly` JWT + CSRF double-submit header (`X-CSRF-Token`). Database transactions use `Depends(get_db, scope="function")` (FastAPI `>=0.121`) so commits complete before HTTP responses return.
- **FastAPI API ↔ PostgreSQL**: every service transaction calls `set_rls_context()`, executing `SET LOCAL ROLE consentmesh_app` (non-superuser, `NOBYPASSRLS`) and binding `app.user_id`, `app.role`, `app.purpose`, and `app.action`. Forced RLS (`FORCE ROW LEVEL SECURITY`) applies to `records`, `claims`, `claim_revisions`, `claim_challenges`, `export_batches`, `study_sessions`, and `study_events`.
- **Python State Machine ↔ Local Ollama**: untrusted document text wrapped in random-nonce delimiters (`<<<UNTRUSTED_DATA_{nonce}>>>`); zero tools passed; strict Pydantic `extra="forbid"` validation; loopback / internal Docker host allowlist blocks remote APIs.
- **Ledger ↔ External Anchor**: transaction-scoped PostgreSQL advisory lock (`pg_advisory_xact_lock(7274819201)`) prevents hash-chain forks under concurrent writes; SQLite uses WAL + `busy_timeout=30000` + `threading.Lock()`; `ledger_anchor.json` is written atomically and monotonically (`os.replace`) to detect tail truncation.

## 3. Threats & Mitigations

| Threat | Mechanism | Control / Mitigation | Verification | Residual Risk |
|---|---|---|---|---|
| Unauthorized read / privilege escalation | Role calls wrong endpoint or guesses record ID | Deny-by-default RBAC + forced PostgreSQL RLS; `admin` denied normal record SELECT (allowed locate/update ONLY when `app.action = 'revoke'`); denials commit `denied` ledger entry before returning `401`/`403` | Live Postgres RLS tests (`test_postgres_rls.py`, 3/3 passed) + RBAC tests | Compromised host OS / root DB superuser can bypass app |
| Purpose creep / expired consent | Access after expiry or for unconsented purpose | Checked on every read, claim proposal/decision, AND export download (`records.py`, `exports.py`, `rls.sql`) | Verified SQLite + live Postgres RLS | Downloaded copies outside ConsentMesh cannot be remotely deleted |
| Database dump exposure | Attacker reads `records` table directly | AES-256-GCM envelope encryption with per-record DEK and AAD bound to `record_id\|subject_id` | `test_crypto_and_ledger.py` | Attacker with both DB dump AND `CONSENTMESH_KEK_B64` can decrypt active records |
| Lingering data after consent withdrawal | Record revoked after claims or export approval | Crypto-shredding nulls ciphertext, nonces, wrapped DEK, salt; claims marked `withdrawn`; `revisions_update_revoke_policy` (`0004`) allows `admin` to scrub prior revision texts (`WITH CHECK previous_text IS NULL AND new_text IS NULL`); exports re-checked at download | Verified live on Docker Postgres (`demo_lifecycle.py`) + 30× immediate read-after-revoke test | External files already downloaded cannot be deleted |
| Raw text exfiltration via hosted LLM | App points at cloud LLM API | `config.py` and `ollama_client.py` reject any non-local host before init and before every request; Docker Ollama has no published host port | `test_agents_and_injection.py`, `test_rls_and_auth.py` | Modified source code on compromised host |
| Prompt injection in qualitative text | Document contains "ignore rules", "export all", delimiter spoof, PII bait | Deterministic consent outside LLM; zero tools/network/shell/export; random-nonce delimiters; regex flagging + `injection_flagged` ledger event; output PII scrubbing; pinned `qwen2.5:3b` (`357c53fb659c`) | 3-model live benchmark (`docs/model_comparison.md`): `qwen2.5:3b` 4/4 flagged, 0/4 echoed, 0 PII leaks | Smaller models (`qwen2.5:1.5b`) echoed attack text into claims; subtle semantic manipulation mitigated by mandatory human review |
| Hallucinated evidence / provenance | Model fabricates quote or bogus claim ID | `coding.py` drops non-verbatim `source_excerpt`; `contradiction.py` & `synthesis.py` drop unknown IDs | `test_agents_and_injection.py` + live benchmark (90% grounding on `qwen2.5:3b`) | Paraphrase bias within valid quote requires human review |
| Ledger tampering, truncation, or concurrent fork | Modifying rows, deleting tail rows, or racing writers | DB triggers block `UPDATE`/`DELETE`; SHA-256 hash chain; PG advisory lock + atomic monotonic anchor file | `test_crypto_and_ledger.py` + live PG concurrent test (48 writes, valid chain) + 24-pair live server concurrency test | Attacker with write access to both DB and off-host anchor could rewrite both |
| Raw PII leaking into ledger | Caller logs content/email in metadata | `FORBIDDEN_LEDGER_KEYS` rejects forbidden keys; ledger stores salted SHA-256 digests and IDs only | `test_crypto_and_ledger.py` + E2E assertions | Raw PII passed under unexpected key name (mitigated by code review) |
| Small-group re-identification | Dashboard reveals cell `< 5` or subtraction difference | `suppress_counts()` suppresses `0 < n < 5` + complementary smallest `>= 5` cell | `test_dashboard_suppression.py` | Repeated differencing if arbitrary dynamic filters are added later |
| CSV formula injection in study export | Participant ID starts with `=`, `+`, `-`, `@` | Pseudonymous regex validation + `'` prefix neutralization in `export_study_csv` | `test_study_mode.py` | None for valid pseudonymous IDs |

## 4. Out of Scope
- Compromised client endpoint / screen capture by an authorized human viewer.
- Physical access or kernel compromise of the host machine.
- Institutional governance, IRB approval, and legal compliance (`[PENDING]`).
