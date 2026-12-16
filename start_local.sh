#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[ACTION REQUIRED] Created .env from .env.example. Add your GROQ_API_KEY and re-run."
  exit 1
fi

if grep -q "your_groq_api_key_here" .env; then
  echo "[ACTION REQUIRED] Replace 'your_groq_api_key_here' in .env with your real GROQ_API_KEY."
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[SETUP] Creating virtual environment and installing dependencies..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi

if [ ! -f "data/omnicontext.db" ]; then
  .venv/bin/python scripts/seed_data.py
fi

echo "[START] Launching FastAPI backend at http://127.0.0.1:8000 ..."
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

cleanup() {
  echo "[STOP] Shutting down FastAPI backend..."
  kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT

sleep 3
echo "[START] Launching OmniContext UI at http://localhost:8501 ..."
.venv/bin/python -m streamlit run frontend/app.py --server.port 8501
