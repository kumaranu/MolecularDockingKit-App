#!/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

APP_ENV="$ROOT/.venv-parity"
WORKER_ENV="$ROOT/.rdock-env"
KEYCLOAK_DIR="$ROOT/var/identity-runtime"
KEYCLOAK="$KEYCLOAK_DIR/keycloak-26.8.3/bin/kc.sh"

if [[ ! -x "$APP_ENV/bin/python" ]]; then
  echo "Run scripts/setup_local_parity.sh first." >&2
  exit 1
fi

export MDK_ENABLE_LOCAL_JOBS=1
export MDK_JOB_TIMEOUT_SECONDS="${MDK_JOB_TIMEOUT_SECONDS:-1800}"
export RBT_ROOT="$WORKER_ENV"

if [[ "${MDK_LOCAL_ACCOUNT:-0}" == "1" ]]; then
  export MDK_ACCOUNT_SECRET="${MDK_ACCOUNT_SECRET:-$(openssl rand -hex 32)}"
fi

pids=()
cleanup() {
  for pid in "${pids[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if [[ "${MDK_LOCAL_ACCOUNT:-0}" == "1" && -x "$KEYCLOAK" ]]; then
  export JAVA_HOME="$KEYCLOAK_DIR/java"
  export KC_BOOTSTRAP_ADMIN_USERNAME="${KC_BOOTSTRAP_ADMIN_USERNAME:-localadmin}"
  export KC_BOOTSTRAP_ADMIN_PASSWORD="${KC_BOOTSTRAP_ADMIN_PASSWORD:-localadmin}"
  "$KEYCLOAK" start-dev \
    --http-host=0.0.0.0 \
    --http-port=8081 \
    --hostname-strict=false \
    --import-realm &
  pids+=("$!")
fi

if [[ -x "$WORKER_ENV/bin/python" ]]; then
  conda run --no-capture-output --prefix "$WORKER_ENV" python -m app.worker &
  pids+=("$!")
fi

"$APP_ENV/bin/python" -m uvicorn app.main:app --host 0.0.0.0 --port 18764
