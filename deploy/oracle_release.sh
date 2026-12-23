#!/usr/bin/bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "usage: oracle_release.sh <release.tar.gz> <release-name>" >&2
  exit 2
fi

release_archive=$1
release_name=$2
app_dir=/home/ubuntu/molecular-docking-kit-app
backup_root=/home/ubuntu/mdk-backups/deployments
incoming_dir=$(mktemp -d /tmp/mdk-release.XXXXXX)
mkdir -p "$backup_root"
backup_dir=$(mktemp -d "$backup_root/.backup.XXXXXX")

tar -C "$incoming_dir" -xzf "$release_archive"

for required in app static pyproject.toml; do
  if [[ ! -e "$incoming_dir/$required" ]]; then
    echo "Release is missing required path: $required" >&2
    exit 1
  fi
done

rsync -a \
  --exclude='/.git/' \
  --exclude='/var/' \
  --exclude='/var-account/' \
  --exclude='/.venv/' \
  --exclude='/.rdock-env/' \
  --exclude='/benchmarks/' \
  "$app_dir/" "$backup_dir/"

rsync -a --delete \
  --exclude='/.git/' \
  --exclude='/var/' \
  --exclude='/var-account/' \
  --exclude='/.venv/' \
  --exclude='/.rdock-env/' \
  --exclude='/benchmarks/' \
  "$incoming_dir/" "$app_dir/"

(
  cd "$app_dir"
  .venv/bin/python -m pip install --disable-pip-version-check -e .
)

rollback() {
  rsync -a --delete \
    --exclude='/.git/' \
    --exclude='/var/' \
    --exclude='/var-account/' \
    --exclude='/.venv/' \
    --exclude='/.rdock-env/' \
    --exclude='/benchmarks/' \
    "$backup_dir/" "$app_dir/"
  sudo -n systemctl restart mdk-web.service mdk-worker.service
}

trap 'rollback; rm -rf "$incoming_dir"' ERR

sudo -n systemctl restart mdk-web.service mdk-worker.service

for attempt in 1 2 3 4 5 6 7 8 9 10; do
  if curl --fail --silent --show-error --max-time 10 \
    "https://moldockingkit.duckdns.org/api/docking" >/tmp/mdk-health.json; then
    break
  fi
  if [[ $attempt -eq 10 ]]; then
    echo "Deployed services failed health check" >&2
    exit 1
  fi
  sleep 3
done

trap - ERR
printf '%s\n' "$release_name" >"$backup_root/current-release"
rm -rf "$incoming_dir"
echo "deployed:$release_name"
