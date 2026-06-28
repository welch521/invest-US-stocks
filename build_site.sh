#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

cd "$ROOT_DIR"
python3 ingest_reports_to_sqlite.py --db investment_agent.db
python3 report_site.py --build-static --output-dir site_dist

echo "Static site ready at: $ROOT_DIR/site_dist"
