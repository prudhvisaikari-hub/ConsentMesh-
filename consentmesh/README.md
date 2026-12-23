# ConsentMesh core prototype
Python 3, standard library only.

    python test_consentmesh.py
    python make_data.py

Use: `Mesh("study.db")`, then `ingest`, `propose`, `decide`, `export`, `revoke`.

## Limits
- The review screen (`python app.py`) runs on demo data in memory. No login or encryption. Do not load real data.
- The coding agent is keyword matching, not a language model.
- Redaction covers emails and Indian mobile numbers only, not names or places.
- Contradiction and synthesis agents and the dashboard are not built.
- The ledger detects edits but not truncation; store the latest hash elsewhere.
- Synthetic excerpts are repetitive templates for testing the pipeline. Rewrite them before a study.
