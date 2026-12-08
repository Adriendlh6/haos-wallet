#!/bin/bash
set -euo pipefail

DATA_DIR="${DATA_DIR:-/data}"
mkdir -p "${DATA_DIR}"

export WALLET_DB_PATH="${DATA_DIR}/wallet.db"
export WALLET_OPTIONS_PATH="${DATA_DIR}/options.json"
export WALLET_HOST="${WALLET_HOST:-0.0.0.0}"
export WALLET_PORT="${WALLET_PORT:-8099}"

if [[ -f "${WALLET_OPTIONS_PATH}" ]]; then
  if python3 -c "import json,sys; sys.exit(0 if json.load(open('${WALLET_OPTIONS_PATH}')).get('multi_user') is True else 1)"; then
    export WALLET_MULTI_USER=1
  fi
fi

echo "Starting HA Finances on ${WALLET_HOST}:${WALLET_PORT}"
echo "Database: ${WALLET_DB_PATH}"
echo "Multi-user: ${WALLET_MULTI_USER:-0}"

cd /opt/wallet
exec python3 -m uvicorn app.main:app \
  --host "${WALLET_HOST}" \
  --port "${WALLET_PORT}"
