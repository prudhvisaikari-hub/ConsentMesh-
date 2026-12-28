# ConsentMesh Setup Guide

## 1. One-Command Startup (Docker Compose — Verified)
Requirements: Docker Engine / Docker Desktop with Compose v2.

```powershell
# Optional: copy and customize secrets/env vars
Copy-Item .env.example .env

# Build and start PostgreSQL 16 (forced RLS), Ollama (local only), FastAPI API (migrations 0001-0004), and Nginx React UI
docker compose up --build
```
Services:
- **Web UI**: `http://127.0.0.1:8080`
- **API**: `http://127.0.0.1:8000` (FastAPI `>=0.121`, `Depends(get_db, scope="function")` commits before HTTP response)
- **PostgreSQL 16**: internal Docker network only (`db:5432`)
- **Ollama**: internal Docker network only (`ollama:11434`)

Pull the pinned local model inside the `ollama` container:
```powershell
docker compose exec ollama ollama pull qwen2.5:3b
```
*(Benchmark digest verified on host: `357c53fb659c`, 1.9 GB — see [model_comparison.md](model_comparison.md).)*

## 2. Running the End-to-End Demo
With the Docker stack running:
```powershell
python scripts/demo_lifecycle.py --base-url http://127.0.0.1:8080
```
Executes: upload synthetic record → propose span-grounded claim → accept as `expert` → request export (`analyst`) → approve export (`expert`) → download export → withdraw consent (`admin`, crypto-shredding body/DEK & scrubbing prior revisions) → confirm `403` read & omitted export → verify hash-chained ledger integrity.

## 3. Running PostgreSQL RLS & Concurrency Tests
```powershell
docker compose exec -T api sh -c "pip install --no-cache-dir -q pytest && CONSENTMESH_TEST_POSTGRES_URL='postgresql+psycopg2://consentmesh:consentmesh@db:5432/consentmesh' pytest -v tests/test_postgres_rls.py tests/test_reliability_live.py -k 'postgres'"
```

## 4. Local Development (Without Docker)
- **One-command Windows launcher**: `.\start.ps1` (starts FastAPI + Vite React UI wired to host Ollama `qwen2.5:3b`).
- Or separately:
  - Backend: `cd backend && python run_dev.py` (`http://127.0.0.1:8000`)
  - Frontend: `cd frontend && npm install && npm run dev` (`http://127.0.0.1:5173`)
  *(Note: Vite 4.5.x runs on Node 16+; Docker builds with Node 20 LTS. Upgrading local Node to `>=20.19.0` is required for `chrome-devtools-mcp` browser automation.)*

## 5. Production Hardening Checklist
- Set `CONSENTMESH_ENV=production` (enforces PostgreSQL, explicit `CONSENTMESH_JWT_SECRET`, and explicit 32-byte `CONSENTMESH_KEK_B64`).
- Set `CONSENTMESH_AUTO_SEED=false`.
- Set `CONSENTMESH_COOKIE_SECURE=true` behind TLS.
- Ship `ledger_anchor.json` checkpoints to an independent off-host append-only store.
- Never load real personal data before institutional ethics approval (`[PENDING]`).
