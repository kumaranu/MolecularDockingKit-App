#!/usr/bin/bash
set -euo pipefail

repo_root=$(git rev-parse --show-toplevel)
hook="$repo_root/.git/hooks/pre-push"

cat >"$hook" <<'HOOK'
#!/usr/bin/bash
set -euo pipefail

while read -r local_ref local_sha remote_ref remote_sha; do
  if [[ "$remote_ref" == "refs/heads/main" ]] || [[ "$local_ref" == "refs/heads/main" ]]; then
    echo "Push blocked: never push directly to main." >&2
    echo "Create or switch to a feature branch, then push the branch and open a PR." >&2
    exit 1
  fi
done
HOOK

chmod +x "$hook"
echo "Installed pre-push guard in $hook"
