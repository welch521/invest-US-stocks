#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
API_PID=""
LOG_DIR="${ROOT_DIR}/logs"
API_LOG="${LOG_DIR}/api-dev.log"

cleanup() {
  if [ -n "${API_PID}" ] && kill -0 "${API_PID}" 2>/dev/null; then
    kill "${API_PID}" 2>/dev/null || true
  fi
}

trap cleanup EXIT INT TERM

cd "${ROOT_DIR}"
mkdir -p "${LOG_DIR}"

if [ -f ".venv/bin/activate" ]; then
  # Reuse the project's Python environment when available.
  # shellcheck disable=SC1091
  source ".venv/bin/activate"
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "npm not found. Install a full Node.js distribution first."
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found."
  exit 1
fi

if ! command -v nc >/dev/null 2>&1; then
  echo "nc not found. Install netcat or check PostgreSQL manually."
  exit 1
fi

if [ ! -f ".env" ]; then
  echo ".env not found."
  exit 1
fi

set -a
# shellcheck disable=SC1091
source ".env"
set +a

if ! nc -z 127.0.0.1 5432 >/dev/null 2>&1; then
  echo "PostgreSQL is not listening on 127.0.0.1:5432."
  echo "Start PostgreSQL first, or change DATABASE_URL in .env."
  exit 1
fi

echo "Importing SQLite data into PostgreSQL"
python3 apps/api/scripts/import_sqlite_to_postgres.py --sqlite "${ROOT_DIR}/investment_agent.db"

echo "Starting API on http://127.0.0.1:8000"
python3 -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000 >"${API_LOG}" 2>&1 &
API_PID=$!

for _ in $(seq 1 20); do
  if ! kill -0 "${API_PID}" 2>/dev/null; then
    echo "API process exited during startup. Recent log:"
    tail -n 80 "${API_LOG}" || true
    exit 1
  fi
  if python3 - <<'PY'
import urllib.request
try:
    with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=1) as response:
        raise SystemExit(0 if response.status == 200 else 1)
except Exception:
    raise SystemExit(1)
PY
  then
    break
  fi
  sleep 1
done

if ! python3 - <<'PY'
import urllib.request
try:
    with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=1) as response:
        raise SystemExit(0 if response.status == 200 else 1)
except Exception:
    raise SystemExit(1)
PY
then
  echo "API health check failed. Recent log:"
  tail -n 80 "${API_LOG}" || true
  exit 1
fi

echo "Starting web on http://127.0.0.1:3000"
cd "${ROOT_DIR}/apps/web"
npm run dev
