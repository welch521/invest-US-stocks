#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "${ROOT_DIR}"

if [ -f ".venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  source ".venv/bin/activate"
fi

if [ ! -f ".env" ]; then
  echo ".env not found."
  exit 1
fi

set -a
# shellcheck disable=SC1091
source ".env"
set +a

if ! command -v nc >/dev/null 2>&1; then
  echo "nc not found."
  exit 1
fi

if ! nc -z 127.0.0.1 5432 >/dev/null 2>&1; then
  echo "PostgreSQL is not listening on 127.0.0.1:5432."
  exit 1
fi

echo "Importing SQLite data into PostgreSQL"
python3 apps/api/scripts/import_sqlite_to_postgres.py --sqlite "${ROOT_DIR}/investment_agent.db"

echo "Starting API on http://127.0.0.1:8000"
exec python3 -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000
