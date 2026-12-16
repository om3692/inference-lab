# OmniContext Turnkey Launcher for Windows (VS Code / Double-Click via start_windows.bat)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[ACTION REQUIRED] Created .env from .env.example." -ForegroundColor Yellow
    Write-Host "Open .env, paste your GROQ_API_KEY (from https://console.groq.com/keys), save, and re-run." -ForegroundColor Yellow
    exit 1
}

$envText = Get-Content ".env" -Raw
if ($envText -match "your_groq_api_key_here") {
    Write-Host "[ACTION REQUIRED] Please replace 'your_groq_api_key_here' in .env with your real GROQ_API_KEY." -ForegroundColor Yellow
    exit 1
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "[SETUP] Creating Python virtual environment (.venv)..." -ForegroundColor Cyan
    python -m venv .venv
    Write-Host "[SETUP] Installing pinned dependencies (first run takes 2-3 minutes)..." -ForegroundColor Cyan
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r requirements.txt
}

if (-not (Test-Path "data/omnicontext.db")) {
    Write-Host "[SETUP] Seeding SQLite database and mock policy PDFs..." -ForegroundColor Cyan
    & $venvPython scripts/seed_data.py
}

Write-Host "[START] Launching FastAPI backend at http://127.0.0.1:8000 ..." -ForegroundColor Green
$backend = Start-Process -FilePath $venvPython -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000" -PassThru -NoNewWindow

Start-Sleep -Seconds 3

Write-Host "[START] Launching OmniContext UI at http://localhost:8501 ..." -ForegroundColor Green
try {
    & $venvPython -m streamlit run frontend/app.py --server.port 8501
}
finally {
    Write-Host "[STOP] Shutting down FastAPI backend..." -ForegroundColor Yellow
    if ($backend -and -not $backend.HasExited) {
        Stop-Process -Id $backend.Id -Force
    }
}
