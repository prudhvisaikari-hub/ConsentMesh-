# One-command local starter for ConsentMesh on Windows (no Docker required).
# Starts FastAPI backend (wired to local Ollama qwen2.5:1.5b if running) + Vite React UI.
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (Test-Path "C:\Users\prudh\AppData\Local\Programs\Python\Python314\python.exe") {
    $Py = "C:\Users\prudh\AppData\Local\Programs\Python\Python314\python.exe"
}

if (-not $env:CONSENTMESH_OLLAMA_MODEL) {
    $env:CONSENTMESH_OLLAMA_MODEL = "qwen2.5:1.5b"
}
if (-not $env:CONSENTMESH_OLLAMA_BASE_URL) {
    $env:CONSENTMESH_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
}

Write-Host "Starting ConsentMesh API on http://127.0.0.1:8000 (model: $env:CONSENTMESH_OLLAMA_MODEL)..." -ForegroundColor Cyan
$api = Start-Process -FilePath $Py -ArgumentList "run_dev.py" -WorkingDirectory "$Root\backend" -PassThru

Write-Host "Starting ConsentMesh UI on http://127.0.0.1:5173..." -ForegroundColor Cyan
$ui = Start-Process -FilePath "npm" -ArgumentList "run", "dev" -WorkingDirectory "$Root\frontend" -PassThru

Write-Host ""
Write-Host "ConsentMesh ready!" -ForegroundColor Green
Write-Host "  Web UI : http://127.0.0.1:5173"
Write-Host "  API    : http://127.0.0.1:8000/health"
Write-Host "  Logins : analyst | expert | reviewer | admin  (password: synthetic-pass-123)"
Write-Host "  Demo   : $Py scripts\demo_lifecycle.py --base-url http://127.0.0.1:8000"
Write-Host "Press Ctrl+C to stop both servers."

try {
    Wait-Process -Id $api.Id, $ui.Id
} finally {
    Stop-Process -Id $api.Id -ErrorAction SilentlyContinue
    Stop-Process -Id $ui.Id -ErrorAction SilentlyContinue
}
