# ConsentMesh

A local-first research workspace where multiple human roles (`analyst`, `expert`, `community_reviewer`, `admin`) and narrow local AI agents (`intake`, `coding`, `contradiction`, `synthesis` + rule-based `privacy_guardian`) analyse sensitive social data with **enforced consent**, **envelope encryption**, **content-free hash-chained auditing**, and **traceable AI provenance**.

> **Synthetic data only.** Do not load real personal data.
> Specification documents `docs/proposal.md` and `docs/execution_pack.md` are currently **`[PENDING]`** (not in this repository).

## Quick start (one command)
```powershell
docker compose up --build
```
- Web UI: `http://127.0.0.1:8080`
- API health: `http://127.0.0.1:8000/health`
- Demo synthetic accounts (dev mode only, password `synthetic-pass-123`): `analyst`, `expert`, `reviewer`, `admin`.
- Pull a local Ollama model (exact tag `[PENDING]`): `docker compose exec ollama ollama pull <model-tag>`

## End-to-end demo (upload → approved export → consent withdrawal)
```powershell
python scripts/demo_lifecycle.py --base-url http://127.0.0.1:8080
```

## Run tests
```powershell
# Backend unit, deny-case, crypto, ledger, agent injection, study & E2E tests
cd backend && pytest -v

# Original core prototype tests (preserved intact)
cd consentmesh && python test_consentmesh.py

# Optional live PostgreSQL RLS test (when Postgres is running)
$env:CONSENTMESH_TEST_POSTGRES_URL="postgresql+psycopg2://consentmesh:consentmesh@127.0.0.1:5432/consentmesh"
pytest backend/tests/test_postgres_rls.py -v
```

## Documentation
- [Setup Guide](docs/setup.md)
- [Threat Model](docs/threat_model.md)
- [Data Management Plan](docs/data_management_plan.md)
- [Known Limits & Unfinished Items](docs/known_limits.md)
- [Paper Skeleton (`[PENDING]` results)](docs/paper_skeleton.md)
- [Simulated Analysis Scripts](analysis/README.md)
- [Non-Negotiable Rules](AGENTS.md)
