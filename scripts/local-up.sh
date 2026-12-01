#!/usr/bin/env bash
# Bring up API (3847) and Web (3848) locally.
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

echo "==> Starting API on :3847"
uvicorn app.main:app --host 0.0.0.0 --port 3847 --reload &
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

echo "==> Starting Web on :3848"
echo "Open http://localhost:3848"
npm run dev -- --port 3848 --host
