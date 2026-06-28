#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
GIT_DIR="${ROOT_DIR}/deploy/repo-git"
REMOTE_URL="${1:-https://github.com/welch521/invest-US-stocks.git}"
BRANCH="${2:-main}"

if [ ! -d "${GIT_DIR}" ]; then
  echo "Git metadata not found at ${GIT_DIR}"
  echo "This repo was prepared with an external git dir. Recreate it before pushing."
  exit 1
fi

git --git-dir="${GIT_DIR}" --work-tree="${ROOT_DIR}" remote remove origin 2>/dev/null || true
git --git-dir="${GIT_DIR}" --work-tree="${ROOT_DIR}" remote add origin "${REMOTE_URL}"

echo "Pushing ${BRANCH} to ${REMOTE_URL}"
exec git --git-dir="${GIT_DIR}" --work-tree="${ROOT_DIR}" push -u origin "${BRANCH}"
