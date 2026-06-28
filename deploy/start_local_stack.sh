#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OS_NAME="$(uname -s)"
DEPLOY_DIR="${ROOT_DIR}/deploy"
LOG_DIR="${DEPLOY_DIR}/logs"
RUN_DIR="${DEPLOY_DIR}/run"
API_LOG="${LOG_DIR}/api.log"
WEB_LOG="${LOG_DIR}/web.log"
API_PID_FILE="${RUN_DIR}/api.pid"
WEB_PID_FILE="${RUN_DIR}/web.pid"

mkdir -p "${LOG_DIR}" "${RUN_DIR}"

log() {
  printf '[start-local] %s\n' "$1"
}

fail() {
  printf '[start-local] ERROR: %s\n' "$1" >&2
  exit 1
}

command_exists() {
  command -v "$1" >/dev/null 2>&1
}

tcp_ready() {
  local host="$1"
  local port="$2"
  python3 - "$host" "$port" <<'PY'
import socket
import sys

host = sys.argv[1]
port = int(sys.argv[2])

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.settimeout(1.0)
try:
    sock.connect((host, port))
except OSError:
    raise SystemExit(1)
finally:
    sock.close()
raise SystemExit(0)
PY
}

wait_for_port() {
  local host="$1"
  local port="$2"
  local attempts="${3:-30}"
  local delay="${4:-1}"
  local i
  for i in $(seq 1 "${attempts}"); do
    if tcp_ready "${host}" "${port}"; then
      return 0
    fi
    sleep "${delay}"
  done
  return 1
}

wait_for_http() {
  local url="$1"
  local attempts="${2:-30}"
  local delay="${3:-1}"
  python3 - "$url" "$attempts" "$delay" <<'PY'
import sys
import time
import urllib.request

url = sys.argv[1]
attempts = int(sys.argv[2])
delay = float(sys.argv[3])

for _ in range(attempts):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            if 200 <= response.status < 500:
                raise SystemExit(0)
    except Exception:
        time.sleep(delay)
raise SystemExit(1)
PY
}

# Load a KEY=VALUE env file without `source`, so values containing spaces work
# even when they are not wrapped in quotes (e.g. APP_NAME=US Market Terminal).
load_env_file() {
  local file="$1"
  local line key value
  while IFS= read -r line || [ -n "${line}" ]; do
    # Strip a trailing carriage return from CRLF files.
    line="${line%$'\r'}"
    # Skip blank lines and comments.
    case "${line}" in
      ''|'#'*) continue ;;
    esac
    # Only handle KEY=VALUE lines; tolerate a leading "export ".
    line="${line#export }"
    [ "${line}" != "${line#*=}" ] || continue
    key="${line%%=*}"
    value="${line#*=}"
    # Drop surrounding matching quotes if the value is already quoted.
    if [ "${value#\"}" != "${value}" ] && [ "${value%\"}" != "${value}" ]; then
      value="${value#\"}"
      value="${value%\"}"
    elif [ "${value#\'}" != "${value}" ] && [ "${value%\'}" != "${value}" ]; then
      value="${value#\'}"
      value="${value%\'}"
    fi
    export "${key}=${value}"
  done < "${file}"
}

ensure_env_file() {
  if [ ! -f "${ROOT_DIR}/.env" ]; then
    log "Creating .env from .env.example"
    cp "${ROOT_DIR}/.env.example" "${ROOT_DIR}/.env"
  fi
  load_env_file "${ROOT_DIR}/.env"
}

parse_database_url() {
  python3 - <<'PY'
from urllib.parse import urlparse
import os

url = os.environ.get("DATABASE_URL", "postgresql://market_user:market_password@127.0.0.1:5432/market_terminal")
parsed = urlparse(url)
print(parsed.hostname or "127.0.0.1")
print(parsed.port or 5432)
PY
}

ensure_python() {
  command_exists python3 || fail "python3 is required. Install Python 3 first."
  if [ ! -d "${ROOT_DIR}/.venv" ]; then
    log "Creating Python virtual environment"
    python3 -m venv "${ROOT_DIR}/.venv"
  fi
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/.venv/bin/activate"
  log "Installing Python dependencies"
  python3 -m pip install --upgrade pip >/dev/null
  python3 -m pip install -r "${ROOT_DIR}/apps/api/requirements.txt" -r "${ROOT_DIR}/apps/worker/requirements.txt"
}

ensure_node() {
  if command_exists npm && command_exists node; then
    return 0
  fi
  case "${OS_NAME}" in
    Darwin)
      if command_exists brew; then
        log "Installing Node.js with Homebrew"
        brew install node
        return 0
      fi
      ;;
    Linux)
      if command_exists apt-get; then
        log "Installing Node.js with apt-get"
        sudo apt-get update && sudo apt-get install -y nodejs npm
        return 0
      elif command_exists dnf; then
        log "Installing Node.js with dnf"
        sudo dnf install -y nodejs npm
        return 0
      elif command_exists pacman; then
        log "Installing Node.js with pacman"
        sudo pacman -Sy --noconfirm nodejs npm
        return 0
      fi
      ;;
  esac
  fail "Node.js/npm is missing. Install Node.js LTS, then rerun this script."
}

ensure_web_dependencies() {
  log "Installing frontend dependencies"
  (
    cd "${ROOT_DIR}/apps/web"
    npm install
  )
}

start_postgres_service() {
  case "${OS_NAME}" in
    Darwin)
      if command_exists brew; then
        if brew list postgresql@16 >/dev/null 2>&1; then
          log "Starting PostgreSQL via Homebrew service postgresql@16"
          brew services start postgresql@16 >/dev/null || true
        elif brew list postgresql >/dev/null 2>&1; then
          log "Starting PostgreSQL via Homebrew service postgresql"
          brew services start postgresql >/dev/null || true
        fi
      fi
      if [ -d "/Applications/Postgres.app" ]; then
        log "Opening Postgres.app"
        open -a Postgres >/dev/null 2>&1 || true
      fi
      ;;
    Linux)
      if command_exists systemctl; then
        log "Starting PostgreSQL via systemctl"
        sudo systemctl start postgresql >/dev/null 2>&1 || true
      elif command_exists service; then
        log "Starting PostgreSQL via service"
        sudo service postgresql start >/dev/null 2>&1 || true
      fi
      ;;
  esac
}

ensure_postgres() {
  command_exists psql || {
    case "${OS_NAME}" in
      Darwin)
        if command_exists brew; then
          log "Installing PostgreSQL client/server with Homebrew"
          brew install postgresql@16
        else
          fail "psql is missing. Install PostgreSQL or Homebrew, then rerun this script."
        fi
        ;;
      Linux)
        if command_exists apt-get; then
          log "Installing PostgreSQL with apt-get"
          sudo apt-get update && sudo apt-get install -y postgresql postgresql-client
        elif command_exists dnf; then
          log "Installing PostgreSQL with dnf"
          sudo dnf install -y postgresql-server postgresql
        elif command_exists pacman; then
          log "Installing PostgreSQL with pacman"
          sudo pacman -Sy --noconfirm postgresql
        else
          fail "psql is missing. Install PostgreSQL, then rerun this script."
        fi
        ;;
      *)
        fail "psql is missing. Install PostgreSQL, then rerun this script."
        ;;
    esac
  }

  local parsed host port
  parsed="$(parse_database_url)"
  host="$(printf '%s\n' "${parsed}" | sed -n '1p')"
  port="$(printf '%s\n' "${parsed}" | sed -n '2p')"

  if ! wait_for_port "${host}" "${port}" 1 0; then
    start_postgres_service
    if ! wait_for_port "${host}" "${port}" 30 1; then
      fail "PostgreSQL is still unavailable at ${host}:${port}. Start it manually, then rerun this script."
    fi
  fi

  log "Bootstrapping local PostgreSQL database and grants"
  "${ROOT_DIR}/setup_local_postgres.sh"
}

pid_is_running() {
  local pid_file="$1"
  if [ ! -f "${pid_file}" ]; then
    return 1
  fi
  local pid
  pid="$(cat "${pid_file}")"
  kill -0 "${pid}" >/dev/null 2>&1
}

start_api() {
  if wait_for_http "http://127.0.0.1:8000/health" 1 0; then
    log "API is already running at http://127.0.0.1:8000"
    return 0
  fi

  log "Importing SQLite data into PostgreSQL"
  python3 "${ROOT_DIR}/apps/api/scripts/import_sqlite_to_postgres.py" --sqlite "${ROOT_DIR}/investment_agent.db"

  log "Starting API in background"
  nohup "${ROOT_DIR}/.venv/bin/python3" -m uvicorn apps.api.app.main:app \
    --host 127.0.0.1 --port 8000 >"${API_LOG}" 2>&1 &
  echo $! >"${API_PID_FILE}"

  if ! wait_for_http "http://127.0.0.1:8000/health" 30 1; then
    tail -n 80 "${API_LOG}" >&2 || true
    fail "API failed to start. Check ${API_LOG}"
  fi
}

start_web() {
  if wait_for_http "http://127.0.0.1:3000/login" 1 0; then
    log "Web is already running at http://127.0.0.1:3000"
    return 0
  fi

  log "Starting web in background"
  nohup bash -lc "cd '${ROOT_DIR}/apps/web' && npm run dev" >"${WEB_LOG}" 2>&1 &
  echo $! >"${WEB_PID_FILE}"

  if ! wait_for_http "http://127.0.0.1:3000/login" 45 1; then
    tail -n 80 "${WEB_LOG}" >&2 || true
    fail "Web failed to start. Check ${WEB_LOG}"
  fi
}

print_summary() {
  cat <<EOF

Local stack is ready.

Frontend:
  http://127.0.0.1:3000

Backend health:
  http://127.0.0.1:8000/health

Admin login:
  username: ${ADMIN_USERNAME:-admin}
  password: ${ADMIN_PASSWORD:-change-me}

Logs:
  API: ${API_LOG}
  Web: ${WEB_LOG}
EOF
}

main() {
  cd "${ROOT_DIR}"
  ensure_env_file
  ensure_python
  ensure_node
  ensure_web_dependencies
  ensure_postgres
  start_api
  start_web
  print_summary
}

main "$@"
