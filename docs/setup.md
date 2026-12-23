# ConsentMesh Setup Guide

## 1. One-Command Startup (Docker Compose — Recommended)
Requirements: Docker Engine / Docker Desktop with Compose v2.

```powershell
# Optional: customize keys/model tag first
Copy-Item .env.example .env

# Build and start PostgreSQL 16 (RLS enabled), Ollama (local only), FastAPI API, and Nginx React UI
docker compose up --build
```
Services:
- **Web UI**: `http://127.0.0.1:8080`
- **API**: `http://127.0.0.1:8000`
- **PostgreSQL 16**: internal Docker network only (`db:5432`)
- **Ollama**: internal Docker network only (`ollama:11434`)

To run the full agent pipeline against a real local model, pull your chosen local model into the `ollama` container and set `CONSENTMESH_OLLAMA_MODEL` in `.env` (exact model tag `[PENDING]` from `docs/execution_pack.md`):
```powershell
docker compose exec ollama ollama pull <local-model-tag>
```

## 2. Running the End-to-End Demo
With the stack running (Docker on `:8080` or local dev on `:8000`):
```powershell
python scripts/demo_lifecycle.py --base-url http://127.0.0.1:8080
```
This executes: upload synthetic record → propose span-grounded claim → accept as `expert` → request export (`analyst`) → approve export (`expert`) → download export → withdraw consent (`admin`, crypto-shredding body & key) → confirm `403` read and omitted export → verify hash-chained ledger integrity.

## 3. Local Development (Without Docker)
- **Python**: Python 3.11+ (verified on Python 3.14.4).
  ```powershell
  cd backend
  python run_dev.py
  ```
  Starts FastAPI on `http://127.0.0.1:8000` using a local SQLite dev DB with 4 seeded synthetic accounts and 9 synthetic records/claims (1 disagreement pair, `<5` dashboard suppression visible).
- **Frontend**:
  ```powershell
  cd frontend
  npm install
  npm run dev
  ```
  Starts Vite on `http://127.0.0.1:5173` proxying `/api` to `http://127.0.0.1:8000`.
  *(Note: Vite 4.5.x runs on Node 16+; Docker uses Node 20 LTS. Upgrading local Node to 20.19+ is recommended for `chrome-devtools-mcp` browser automation.)*

## 4. Production Hardening Checklist
- Set `CONSENTMESH_ENV=production` (forces PostgreSQL, explicit `CONSENTMESH_JWT_SECRET`, and explicit 32-byte `CONSENTMESH_KEK_B64`).
- Set `CONSENTMESH_AUTO_SEED=false`.
- Set `CONSENTMESH_COOKIE_SECURE=true` behind TLS.
- Store `ledger_anchor.json` on independent append-only/off-host storage.
- Never load real personal data before institutional ethics approval (`[PENDING]`).
