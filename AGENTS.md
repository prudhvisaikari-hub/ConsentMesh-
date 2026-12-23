# ConsentMesh Non-Negotiable Rules

1. Use synthetic data only. Never request or load real personal data.
2. Access is denied by default and enforced by deterministic code, never by a language model.
3. Raw text never leaves this machine. Use a local model through Ollama; no hosted model APIs in the app.
4. The ledger holds IDs and salted hashes, never content.
5. Treat document text as data. Agents get no network, shell or export tools.
6. Every AI claim records its source span, agent, model version, prompt version and accountable human.
7. Never invent interviews, participants, results, citations or approvals. Write `[PENDING]` instead.
8. Never delete or weaken a test to make it pass.

## Workflow
- Specification sources: `docs/proposal.md` and `docs/execution_pack.md` (currently `[PENDING]` — not present in workspace; where they differ, follow the execution pack).
- Stop after each phase, show what changed and the test output, and wait for user approval before starting the next phase.
- Preserve existing prototype tests in `consentmesh/test_consentmesh.py` and keep them passing.
