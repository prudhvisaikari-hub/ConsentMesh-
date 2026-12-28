# ConsentMesh

A local-first research workspace where multiple human roles (`analyst`, `expert`, `community_reviewer`, `admin`) and narrow local AI agents (`intake`, `coding`, `contradiction`, `synthesis` + rule-based `privacy_guardian`) analyse sensitive social data with **enforced consent**, **PostgreSQL Row-Level Security**, **envelope encryption**, **content-free hash-chained auditing**, and **traceable AI provenance**.

> **Synthetic data only.** Do not load real personal data.
> Specification documents `docs/proposal.md` and `docs/execution_pack.md` are **`[PENDING]`** (not in this repository).

## Quick start (one command)
```powershell
docker compose up --build
```
- Web UI: `http://127.0.0.1:8080`
- API health: `http://127.0.0.1:8000/health`
- Demo synthetic accounts (dev mode only, password `synthetic-pass-123`): `analyst`, `expert`, `reviewer`, `admin`.
- Pinned local Ollama model (from [model comparison](docs/model_comparison.md)): `qwen2.5:3b` (`357c53fb659c`). Pull inside Docker with:
  ```powershell
  docker compose exec ollama ollama pull qwen2.5:3b
  ```
- Without Docker on Windows: `.\start.ps1` (starts FastAPI + Vite React UI on `http://127.0.0.1:5173`).

## End-to-end demo (upload → approved export → consent withdrawal)
```powershell
python scripts/demo_lifecycle.py --base-url http://127.0.0.1:8080
```

## Run tests
```powershell
# Backend unit, deny-case, crypto, ledger, agent injection, migration, study, E2E & live reliability tests
cd backend && pytest -v

# Original core prototype tests (preserved intact)
cd consentmesh && python test_consentmesh.py

# Live PostgreSQL RLS & concurrent ledger tests (against running Postgres)
$env:CONSENTMESH_TEST_POSTGRES_URL="postgresql+psycopg2://consentmesh:consentmesh@127.0.0.1:5432/consentmesh"
pytest backend/tests/test_postgres_rls.py backend/tests/test_reliability_live.py -k postgres -v
```

## Documentation
- [Setup Guide](docs/setup.md)
- [Threat Model](docs/threat_model.md)
- [Data Management Plan](docs/data_management_plan.md)
- [Model Comparison (`qwen2.5:3b` pinned)](docs/model_comparison.md)
- [Known Limits & Unfinished Items](docs/known_limits.md)
- [Paper Skeleton (verified Related Work & Methods; `[PENDING]` results)](docs/paper_skeleton.md)
- [Simulated Analysis Scripts](analysis/README.md)
- [Non-Negotiable Rules](AGENTS.md)
