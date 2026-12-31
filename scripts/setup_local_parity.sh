#!/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

APP_ENV="$ROOT/.venv-parity"
WORKER_ENV="$ROOT/.rdock-env"
KEYCLOAK_DIR="$ROOT/var/identity-runtime"
KEYCLOAK_VERSION="26.8.3"

PYTHON=
for candidate in "$ROOT/.venv/bin/python" python3.12 python3 python; do
  if [[ -x "$candidate" ]]; then
    candidate_path="$candidate"
  elif command -v "$candidate" >/dev/null 2>&1; then
    candidate_path="$(command -v "$candidate")"
  else
    continue
  fi
  if "$candidate_path" - <<'PY' >/dev/null 2>&1
import sys
raise SystemExit(0 if (3, 10) <= sys.version_info[:2] < (3, 13) else 1)
PY
  then
    PYTHON="$candidate_path"
    break
  fi
done
if [[ -z "$PYTHON" ]]; then
  echo "Python 3.10–3.12 is required." >&2
  exit 1
fi

"$PYTHON" -m venv "$APP_ENV"
"$APP_ENV/bin/python" -m pip install --upgrade pip
"$APP_ENV/bin/python" -m pip install --disable-pip-version-check -e "$ROOT"
"$APP_ENV/bin/python" -m pip install --disable-pip-version-check -e "$ROOT[test]"
"$APP_ENV/bin/python" -m pip install --disable-pip-version-check -e "$ROOT[mep]"
"$APP_ENV/bin/python" -m pip install --disable-pip-version-check -e "$ROOT[calculators]"
"$APP_ENV/bin/python" -m pip install --disable-pip-version-check -e "$ROOT[md]"

if command -v conda >/dev/null 2>&1; then
  if [[ -x "$WORKER_ENV/bin/python" ]]; then
    conda env update --prefix "$WORKER_ENV" --file "$ROOT/environment-docking.yml"
  else
    conda env create -y --prefix "$WORKER_ENV" --file "$ROOT/environment-docking.yml"
  fi
  conda run --no-capture-output --prefix "$WORKER_ENV" python -m pip install --disable-pip-version-check \
    -e "$ROOT[calculators]"
else
  echo "Conda is not installed; the app environment was created, but .rdock-env was not." >&2
fi

if [[ ! -x "$KEYCLOAK_DIR/keycloak-$KEYCLOAK_VERSION/bin/kc.sh" ]]; then
  if command -v conda >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
    mkdir -p "$KEYCLOAK_DIR"
    conda create -y --prefix "$KEYCLOAK_DIR/java" -c conda-forge openjdk=21
    curl -fL "https://github.com/keycloak/keycloak/releases/download/$KEYCLOAK_VERSION/keycloak-$KEYCLOAK_VERSION.tar.gz" \
      -o "$KEYCLOAK_DIR/keycloak.tar.gz"
    echo "93c1f35fe34d210332c54f16ce7feb6e01b4da456baa5d6700d18125b98e2641  $KEYCLOAK_DIR/keycloak.tar.gz" \
      | sha256sum -c -
    tar -xzf "$KEYCLOAK_DIR/keycloak.tar.gz" -C "$KEYCLOAK_DIR"
    mkdir -p "$KEYCLOAK_DIR/keycloak-$KEYCLOAK_VERSION/data/import"
    cp "$ROOT/keycloak/mdk-local-realm.json" \
      "$KEYCLOAK_DIR/keycloak-$KEYCLOAK_VERSION/data/import/"
  fi
fi

echo "Local parity setup complete."
echo "App environment: $APP_ENV"
echo "Worker environment: $WORKER_ENV"
