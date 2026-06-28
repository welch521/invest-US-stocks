#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "${ROOT_DIR}"

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

if ! command -v psql >/dev/null 2>&1; then
  echo "psql not found. Install PostgreSQL client tools first."
  exit 1
fi

PARSED="$(python3 - <<'PY'
from urllib.parse import urlparse
import os

url = os.environ.get("DATABASE_URL", "postgresql://market_user:market_password@127.0.0.1:5432/market_terminal")
parsed = urlparse(url)
print(parsed.hostname or "127.0.0.1")
print(parsed.port or 5432)
print(parsed.username or "market_user")
print(parsed.password or "market_password")
print((parsed.path or "/market_terminal").lstrip("/"))
PY
)"

DB_HOST="$(printf '%s\n' "${PARSED}" | sed -n '1p')"
DB_PORT="$(printf '%s\n' "${PARSED}" | sed -n '2p')"
DB_USER="$(printf '%s\n' "${PARSED}" | sed -n '3p')"
DB_PASSWORD="$(printf '%s\n' "${PARSED}" | sed -n '4p')"
DB_NAME="$(printf '%s\n' "${PARSED}" | sed -n '5p')"

# Superuser bootstrap differs per OS:
#   - macOS/Homebrew: the current user is a superuser reachable over TCP.
#   - Linux: the "postgres" superuser is reachable over the local socket (peer auth).
OS_NAME="$(uname -s)"
if [ "${OS_NAME}" = "Linux" ]; then
  PSQL_SUPER=(sudo -u postgres psql -p "${DB_PORT}")
  CREATEDB_SUPER=(sudo -u postgres createdb -p "${DB_PORT}")
else
  PSQL_SUPER=(psql -h "${DB_HOST}" -p "${DB_PORT}")
  CREATEDB_SUPER=(createdb -h "${DB_HOST}" -p "${DB_PORT}")
fi

echo "Preparing PostgreSQL role and database on ${DB_HOST}:${DB_PORT}"

"${PSQL_SUPER[@]}" postgres <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${DB_USER}') THEN
    EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', '${DB_USER}', '${DB_PASSWORD}');
  ELSE
    EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L', '${DB_USER}', '${DB_PASSWORD}');
  END IF;
END
\$\$;
SQL

if ! "${PSQL_SUPER[@]}" postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '${DB_NAME}'" | grep -q 1; then
  "${CREATEDB_SUPER[@]}" -O "${DB_USER}" "${DB_NAME}"
fi

"${PSQL_SUPER[@]}" postgres <<SQL
ALTER DATABASE "${DB_NAME}" OWNER TO "${DB_USER}";
GRANT ALL PRIVILEGES ON DATABASE "${DB_NAME}" TO "${DB_USER}";
SQL

"${PSQL_SUPER[@]}" "${DB_NAME}" <<SQL
ALTER SCHEMA public OWNER TO "${DB_USER}";
GRANT ALL ON SCHEMA public TO "${DB_USER}";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO "${DB_USER}";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO "${DB_USER}";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO "${DB_USER}";
SQL

echo "PostgreSQL bootstrap complete for database '${DB_NAME}' and role '${DB_USER}'."
