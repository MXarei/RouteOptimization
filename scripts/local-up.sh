#!/usr/bin/env bash
# Bring up API (8000) and Web (5173) locally.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_DIR="$ROOT/apps/api"
WEB_DIR="$ROOT/apps/web"

echo "==> API setup"
cd "$API_DIR"
if [[ ! -d .venv ]]; then
  python3 -m venv .venv || python -m venv .venv
fi
# shellcheck disable=SC1091
if [[ -f .venv/bin/activate ]]; then
  source .venv/bin/activate
else
  # Windows Git Bash
  # shellcheck disable=SC1091
  source .venv/Scripts/activate
fi
pip install -q -r requirements.txt

echo "==> Starting API on :8000"
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload &
API_PID=$!

cleanup() {
  echo "==> Stopping API (pid $API_PID)"
  kill "$API_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "==> Web setup"
cd "$WEB_DIR"
if [[ ! -d node_modules ]]; then
  npm install
fi

echo "==> Starting Web on :5173"
echo "Open http://localhost:5173"
npm run dev
