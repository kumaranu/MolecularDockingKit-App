#!/usr/bin/bash
set -euo pipefail

HOST="${ORACLE_HOST:-170.9.27.117}"
USER_NAME="${ORACLE_USER:-ubuntu}"
SSH_KEY="${ORACLE_SSH_KEY:-$HOME/Downloads/ssh-key-2026-12-21.key}"
APP_DIR="${ORACLE_APP_DIR:-/home/ubuntu/molecular-docking-kit-app}"
PUBLIC_URL="${ORACLE_PUBLIC_URL:-https://moldockingkit.duckdns.org}"
RELEASE_REF="${ORACLE_RELEASE_REF:-HEAD}"
RELEASE_PATCH="${ORACLE_RELEASE_PATCH:-}"
PRESERVE_EXISTING="${ORACLE_PRESERVE_EXISTING:-0}"
INSTALL_HOSTED_CALCULATORS="${ORACLE_INSTALL_HOSTED_CALCULATORS:-0}"

for flag in "$PRESERVE_EXISTING" "$INSTALL_HOSTED_CALCULATORS"; do
  if [[ "$flag" != "0" && "$flag" != "1" ]]; then
    echo "Deployment flags must be 0 or 1." >&2
    exit 1
  fi
done

if [[ ! -f "$SSH_KEY" ]]; then
  echo "SSH private key not found: $SSH_KEY" >&2
  exit 1
fi
chmod 600 "$SSH_KEY"

echo "Testing SSH access..."
ssh -o BatchMode=yes -o ConnectTimeout=15 -o IdentitiesOnly=yes \
  -i "$SSH_KEY" "$USER_NAME@$HOST" \
  'test -d /home/ubuntu/molecular-docking-kit-app && echo ORACLE_SSH_READY'

echo "Running local tests..."
.venv/bin/python -m pytest -q

release_name="local-$(git rev-parse --short=12 "$RELEASE_REF")-$(date -u +%Y%m%dT%H%M%SZ)"
release_archive=$(mktemp /tmp/mdk-release.XXXXXX.tgz)
incoming_dir=$(mktemp -d /tmp/mdk-release.XXXXXX)
trap 'rm -rf "$incoming_dir" "$release_archive"' EXIT

echo "Packaging $release_name..."
git archive --format=tgz "$RELEASE_REF" > "$release_archive"
tar -tzf "$release_archive" >/dev/null
tar -C "$incoming_dir" -xzf "$release_archive"

if [[ -n "$RELEASE_PATCH" ]]; then
  RELEASE_PATCH=$(realpath "$RELEASE_PATCH")
  (cd "$incoming_dir" && git apply --check "$RELEASE_PATCH" && git apply "$RELEASE_PATCH")
  tar -C "$incoming_dir" -czf "$release_archive" .
fi

for required in app static pyproject.toml; do
  if [[ ! -e "$incoming_dir/$required" ]]; then
    echo "Release is missing required path: $required" >&2
    exit 1
  fi
done

echo "Uploading release..."
scp -o BatchMode=yes -o IdentitiesOnly=yes -i "$SSH_KEY" \
  "$release_archive" "$USER_NAME@$HOST:/tmp/$release_name.tgz"

echo "Backing up and deploying on Oracle..."
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$SSH_KEY" \
  "$USER_NAME@$HOST" "RELEASE_NAME='$release_name' APP_DIR='$APP_DIR' PUBLIC_URL='$PUBLIC_URL' PRESERVE_EXISTING='$PRESERVE_EXISTING' INSTALL_HOSTED_CALCULATORS='$INSTALL_HOSTED_CALCULATORS' bash -s" <<'REMOTE'
set -euo pipefail

backup_root=/home/ubuntu/mdk-backups/local-deployments
mkdir -p "$backup_root"
backup_dir=$(mktemp -d "$backup_root/$RELEASE_NAME-backup.XXXXXX")
incoming_dir=$(mktemp -d /tmp/mdk-release.XXXXXX)
sync_options=(-a)
if [[ "$PRESERVE_EXISTING" != "1" ]]; then
  sync_options+=(--delete)
fi

rollback() {
  rsync "${sync_options[@]}" \
    --exclude='/.git/' \
    --exclude='/var/' \
    --exclude='/var-account/' \
    --exclude='/.venv/' \
    --exclude='/.rdock-env/' \
    --exclude='/benchmarks/' \
    "$backup_dir/" "$APP_DIR/"
  sudo -A systemctl restart mdk-web.service mdk-worker.service
}
trap 'rollback' ERR

tar -C "$incoming_dir" -xzf "/tmp/$RELEASE_NAME.tgz"

rsync -a \
  --exclude='/.git/' \
  --exclude='/var/' \
  --exclude='/var-account/' \
  --exclude='/.venv/' \
  --exclude='/.rdock-env/' \
  --exclude='/benchmarks/' \
  "$APP_DIR/" "$backup_dir/"

rsync "${sync_options[@]}" \
  --exclude='/.git/' \
  --exclude='/var/' \
  --exclude='/var-account/' \
  --exclude='/.venv/' \
  --exclude='/.rdock-env/' \
  --exclude='/benchmarks/' \
  "$incoming_dir/" "$APP_DIR/"

cd "$APP_DIR"
.venv/bin/python -m pip install --disable-pip-version-check -e .
 .venv/bin/python -m pip install --disable-pip-version-check -e '.[mep]'
 .venv/bin/python -m pip install --disable-pip-version-check -e '.[calculators]'
 .venv/bin/python -m pip install --disable-pip-version-check -e '.[md]'
mkdir -p "$APP_DIR/models"
test -f "$APP_DIR/models/MACE_model_cpu_double.model" || {
  echo "Referenced MACE model is missing: $APP_DIR/models/MACE_model_cpu_double.model" >&2
  exit 1
}
if [[ -x "$APP_DIR/../mdk-admet-stage-20261222-4442a1ba/.venv/bin/python" ]]; then
  "$APP_DIR/../mdk-admet-stage-20261222-4442a1ba/.venv/bin/python" -m pip install --disable-pip-version-check \
    'ase-md-workflows @ git+https://github.com/kumaranu/ase-md-workflows.git@749a2b4d1399266afef30ea222f8839593ea18b4'
fi
if [[ -x "$APP_DIR/.rdock-env/bin/python" ]]; then
  if [[ "$INSTALL_HOSTED_CALCULATORS" == "1" ]]; then
    "$APP_DIR/var/micromamba/bin/micromamba" install -y -p "$APP_DIR/.rdock-env" \
      -c conda-forge xtb=6.7.1 xtb-python=22.1
    test -f "$APP_DIR/.rdock-env/share/xtb/param_gfn0-xtb.txt"
    mkdir -p "$APP_DIR/.rdock-env/etc/conda/activate.d"
    cat > "$APP_DIR/.rdock-env/etc/conda/activate.d/mdk-xtb-path.sh" <<'ACTIVATE'
export XTBPATH="${CONDA_PREFIX}/share/xtb${XTBPATH:+:$XTBPATH}"
ACTIVATE
  fi
  "$APP_DIR/.rdock-env/bin/python" -m pip install --disable-pip-version-check -e '.[calculators]'
  "$APP_DIR/.rdock-env/bin/python" -m pip install --disable-pip-version-check \
    'ase-md-workflows @ git+https://github.com/kumaranu/ase-md-workflows.git@749a2b4d1399266afef30ea222f8839593ea18b4'
  "$APP_DIR/.rdock-env/bin/python" -m pip install --disable-pip-version-check \
    'ase-ts-mep-workflows @ git+https://github.com/kumaranu/ase-ts-mep-workflows.git@9ea8c1685e8671c07bbbff0b38935866346321ed'
  "$APP_DIR/.rdock-env/bin/python" -m pip install --disable-pip-version-check \
    'mace-torch>=0.3.3,<0.4' 'torch>=2.4,<2.10'
fi
if [[ "$INSTALL_HOSTED_CALCULATORS" == "1" ]]; then
  "$APP_DIR/var/micromamba/bin/micromamba" run -p "$APP_DIR/.rdock-env" \
    env MDK_LOCAL_ACCOUNT=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python - <<'PY'
import json
import math
import os
import tempfile
from pathlib import Path

import numpy as np
import pyscf
from ase import Atoms
from xtb.ase.calculator import XTB

from app.executors.calculator import _execute_calculator

parameter_dir = str(Path(os.environ["CONDA_PREFIX"]) / "share" / "xtb")
if parameter_dir not in os.environ.get("XTBPATH", "").split(os.pathsep):
    raise SystemExit("xTB parameter directory is missing from XTBPATH.")

with tempfile.TemporaryDirectory() as workdir:
    os.environ["MDK_DATA_DIR"] = workdir
    os.environ["MDK_HOSTED_CALCULATORS"] = "1"
    for method in ("GFN0-xTB", "GFN2-xTB"):
        result = _execute_calculator({
            "id": method,
            "name": "water",
            "geometry_xyz": "3\nwater\nO 0 0 0\nH 0 0.757 0.586\nH 0 -0.757 0.586\n",
            "config": json.dumps({
                "engine": "xtb", "executable": "server-managed", "method": method,
                "basis": "none", "charge": 0, "multiplicity": 1, "nprocs": 1,
            }),
        })
        if not math.isfinite(result["energy_ev"]):
            raise SystemExit(f"{method} returned a non-finite energy.")
        atoms = Atoms("OH2", positions=[[0, 0, 0], [0, 0.757, 0.586], [0, -0.757, 0.586]])
        atoms.calc = XTB(method=method, verbosity=0)
        if not np.isfinite(atoms.get_forces()).all():
            raise SystemExit(f"{method} returned non-finite forces.")
        print(f"{method}: single-point energy and forces verified")
PY
  test -x "$APP_DIR/.rdock-env/bin/xtb"
fi

for python_bin in "$APP_DIR/.venv/bin/python" "$APP_DIR/.rdock-env/bin/python"; do
  if [[ -x "$python_bin" ]]; then
    "$python_bin" - <<'PY'
try:
    import mace
    import e3nn
    from mace.calculators import MACECalculator
except Exception as exc:
    raise SystemExit(f"MACE dependency check failed: {exc}")
PY
  fi
done

sudo -A systemctl restart mdk-web.service mdk-worker.service

for attempt in 1 2 3 4 5 6 7 8 9 10; do
  root_status=$(curl --silent --show-error --output /tmp/mdk-health.html \
    --write-out '%{http_code}' --max-time 10 "$PUBLIC_URL/" || true)
  api_status=$(curl --silent --show-error --output /tmp/mdk-health.json \
    --write-out '%{http_code}' --max-time 10 "$PUBLIC_URL/api/docking" || true)
  if [[ "$root_status" == "200" ]] && {
    [[ "$api_status" == "200" ]] || [[ "$api_status" == "401" ]];
  }; then
    printf '%s\n' "$RELEASE_NAME" >"$backup_root/current-release"
    rm -rf "$incoming_dir"
    rm -f "/tmp/$RELEASE_NAME.tgz"
    echo "DEPLOYED:$RELEASE_NAME"
    exit 0
  fi
  if [[ $attempt -eq 10 ]]; then
    echo "Health check failed after 10 attempts" >&2
    exit 1
  fi
  sleep 3
done
REMOTE
