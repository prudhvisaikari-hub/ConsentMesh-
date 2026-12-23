# ConsentMesh Threat Model

> Status: Living document. Re-review before any deployment beyond synthetic testing.

## 1. Protected Assets
1. **Sensitive qualitative record bodies** (synthetic during development).
2. **Consent parameters** (`allowed_purposes`, `allowed_roles`, `expires_at`, `revoked`).
3. **Per-record Data Encryption Keys (DEKs)** and the server **Key Encryption Key (KEK)**.
4. **Provenance & accountability records** (claim span offsets, model/prompt versions, accountable human).
5. **Audit ledger integrity** (ordering, completeness, zero raw content leakage).
6. **Small-group privacy** in aggregate dashboards (`k < 5` suppression).

## 2. Trust Boundaries
- **Browser UI ↔ FastAPI API**: untrusted client input; cookie auth requires `HttpOnly` JWT + CSRF double-submit header (`X-CSRF-Token`).
- **FastAPI API ↔ PostgreSQL**: per-transaction session context (`app.user_id`, `app.role`, `app.purpose`, `app.action`) consumed by forced Row-Level Security (`FORCE ROW LEVEL SECURITY`). Non-superuser role `consentmesh_app` cannot bypass RLS.
- **Python State Machine ↔ Local Ollama**: untrusted document text wrapped in random-nonce delimiters (`<<<UNTRUSTED_DATA_{nonce}>>>`); zero tools passed; strict Pydantic `extra="forbid"` output validation; loopback / internal Docker host allowlist blocks remote APIs.
- **Ledger ↔ External Anchor**: independent `ledger_anchors` table and `ledger_anchor.json` checkpoint file detect tail truncation.

## 3. Threats & Mitigations

| Threat | Mechanism | Control / Mitigation | Residual Risk |
|---|---|---|---|
| Unauthorized read / privilege escalation | Role calls wrong endpoint or guesses record ID | Deny-by-default RBAC matrix + PostgreSQL RLS + `admin` blocked from raw bodies unless explicitly listed; denials return `403` and log to ledger | Compromised host OS / root DB superuser can bypass app |
| Purpose creep / expired consent | Accessing record after expiry or for unconsented purpose | Checked on every read, claim proposal/decision, AND export download (`records.py`, `exports.py`, `rls.sql`) | Downloaded copies outside ConsentMesh cannot be remotely deleted |
| Database dump exposure | Attacker reads `records` table directly | AES-256-GCM envelope encryption with per-record DEK and AAD bound to `record_id\|subject_id` | Attacker with both DB dump AND `CONSENTMESH_KEK_B64` env secret can decrypt active records |
| Lingering data after consent withdrawal | Record revoked after claims or export approval | Crypto-shredding nulls ciphertext, nonces, wrapped DEK, salt; claims marked `withdrawn` with text & prior revision texts scrubbed; approved exports re-checked at download | External ledger keeps only IDs/salted hashes (intentional) |
| Raw text exfiltration via hosted LLM | App accidentally points at cloud LLM API | `config.py` and `ollama_client.py` reject any non-local host before init and before every request; Docker Ollama is not port-published | Misconfigured host firewall or modified source code |
| Prompt injection in qualitative text | Document contains "ignore rules", "export all", delimiter spoof, etc. | Deterministic consent enforced outside LLM; zero tools/network/shell/export granted to agents; random-nonce delimiters; regex flagging + `injection_flagged` ledger event; output PII scrubbing | Subtle semantic manipulation of theme label inside valid JSON schema (mitigated by mandatory human review & provenance) |
| Hallucinated evidence / provenance | Model fabricates quote or cites bogus claim ID | `coding.py` drops claims whose `source_excerpt` is not a verbatim substring of redacted source; `contradiction.py` & `synthesis.py` drop unknown IDs | Paraphrase bias within valid quote requires human review |
| Ledger tampering or truncation | Modifying rows or deleting tail rows | DB triggers block `UPDATE`/`DELETE`; SHA-256 hash chain; `ledger_anchors` + external `ledger_anchor.json` detect truncation | Attacker with write access to both DB and anchor file could rewrite both |
| Raw PII leaking into ledger | Caller logs content or email into ledger metadata | `FORBIDDEN_LEDGER_KEYS` rejects forbidden keys; ledger stores salted SHA-256 digests and IDs only | Caller placing raw PII under an unexpected key name (mitigated by code review & tests) |
| Small-group re-identification | Dashboard shows cell count `< 5` or allows subtraction from total | `suppress_counts()` suppresses `0 < n < 5` **plus** complementary suppression of the smallest `>= 5` cell when only 1 cell is suppressed | Repeated differencing across arbitrary future filter combinations (not yet exposed) |
| CSV formula injection in study export | Participant input starts with `=`, `+`, `-`, `@` | Pseudonymous ID regex restricts input AND `export_study_csv` prefixes dangerous cells with `'` | None for valid pseudonymous IDs |

## 4. Out of Scope
- Compromised client endpoint / screen capture by an authorized human viewer.
- Physical access or kernel compromise of the host machine.
- Institutional governance, IRB approval, and legal compliance (`[PENDING]`).
