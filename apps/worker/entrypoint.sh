#!/usr/bin/env bash
set -euo pipefail

CRON_SCHEDULE="${CRON_SCHEDULE:-15 8 * * *}"
PYTHON_BIN="${PYTHON_BIN:-/usr/local/bin/python}"
JOB_FILE=/etc/cron.d/market-terminal

echo "${CRON_SCHEDULE} root cd /workspace && ${PYTHON_BIN} apps/worker/worker.py >> /var/log/cron.log 2>&1" > "${JOB_FILE}"
chmod 0644 "${JOB_FILE}"
crontab "${JOB_FILE}"
touch /var/log/cron.log

echo "[$(date)] bootstrapping immediate worker run" >> /var/log/cron.log
${PYTHON_BIN} /workspace/apps/worker/worker.py >> /var/log/cron.log 2>&1 || true

cron
tail -f /var/log/cron.log
