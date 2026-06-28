#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "${ROOT_DIR}"

if [ ! -f ".env" ]; then
  echo ".env not found."
  exit 1
fi

set -a
# shellcheck disable=SC1091
source ".env"
set +a

cd "${ROOT_DIR}/apps/web"
echo "Starting web on http://127.0.0.1:3000"
exec npm run dev
