#!/bin/bash
set -euo pipefail

DATA_DIR="${DATA_DIR:-/data}"
mkdir -p "${DATA_DIR}"

export WALLET_DB_PATH="${DATA_DIR}/wallet.db"
export WALLET_OPTIONS_PATH="${DATA_DIR}/options.json"
export WALLET_HOST="${WALLET_HOST:-0.0.0.0}"
export WALLET_PORT="${WALLET_PORT:-8099}"
export WALLET_SSL_PORT="${WALLET_SSL_PORT:-8150}"

SSL_ENABLED=0
CERTFILE="fullchain.pem"
KEYFILE="privkey.pem"

if [[ -f "${WALLET_OPTIONS_PATH}" ]]; then
  eval "$(
    python3 - <<'PY'
import json
import os
import shlex

path = os.environ["WALLET_OPTIONS_PATH"]
try:
    options = json.load(open(path, encoding="utf-8"))
except Exception:
    options = {}

def emit(key, value):
    print(f"{key}={shlex.quote(str(value))}")

emit("SSL_ENABLED", 1 if options.get("ssl") is True else 0)
emit("CERTFILE", options.get("certfile") or "fullchain.pem")
emit("KEYFILE", options.get("keyfile") or "privkey.pem")
if options.get("multi_user") is True:
    print("export WALLET_MULTI_USER=1")
PY
  )"
fi

echo "Starting HA Finances on ${WALLET_HOST}:${WALLET_PORT} (HTTP)"
echo "Database: ${WALLET_DB_PATH}"
echo "Multi-user: ${WALLET_MULTI_USER:-0}"
echo "SSL option: ${SSL_ENABLED}"

cd /opt/wallet

PIDS=()
cleanup() {
  local pid
  for pid in "${PIDS[@]:-}"; do
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
    fi
  done
  for pid in "${PIDS[@]:-}"; do
    wait "${pid}" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

# Ingress + direct HTTP always on 8099.
python3 -m uvicorn app.main:app \
  --host "${WALLET_HOST}" \
  --port "${WALLET_PORT}" &
PIDS+=($!)

if [[ "${SSL_ENABLED}" == "1" ]]; then
  CERT_PATH="/ssl/${CERTFILE}"
  KEY_PATH="/ssl/${KEYFILE}"
  if [[ -f "${CERT_PATH}" && -f "${KEY_PATH}" ]]; then
    echo "Starting HTTPS on ${WALLET_HOST}:${WALLET_SSL_PORT}"
    echo "Cert: ${CERT_PATH}"
    echo "Key: ${KEY_PATH}"
    python3 -m uvicorn app.main:app \
      --host "${WALLET_HOST}" \
      --port "${WALLET_SSL_PORT}" \
      --ssl-certfile "${CERT_PATH}" \
      --ssl-keyfile "${KEY_PATH}" &
    PIDS+=($!)
  else
    echo "SSL enabled but certificate files missing:"
    echo "  expected ${CERT_PATH}"
    echo "  expected ${KEY_PATH}"
    echo "Continuing with HTTP only on ${WALLET_PORT}."
  fi
fi

# Exit when the first child exits; trap cleans up the rest.
wait -n "${PIDS[@]}"
EXIT_CODE=$?
exit "${EXIT_CODE}"
