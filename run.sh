#!/usr/bin/env bash
# Launch HubLite. Builds the web UI first if it hasn't been built yet.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export PATH="$HOME/.bun/bin:$HOME/.local/bin:$PATH"

rebuild=0
if [[ "${1:-}" == "--build" ]]; then
  rebuild=1
  shift
fi

if [[ ! -f ui/dist/index.html || "$rebuild" == "1" || "${HUBLITE_REBUILD:-0}" == "1" ]]; then
  if ! command -v bun >/dev/null 2>&1; then
    echo "HubLite: bun is required to build the UI (https://bun.sh)." >&2
    exit 1
  fi
  echo "HubLite: building UI…" >&2
  (cd ui && bun run build)
fi

exec python3 app/main.py "$@"
