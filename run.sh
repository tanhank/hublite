#!/usr/bin/env bash
# Launch HubLite. Builds the web UI first if it hasn't been built yet.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export PATH="$HOME/.bun/bin:$HOME/.local/bin:$PATH"

rebuild=0
if [[ "${1:-}" == "--build" ]]; then
  rebuild=1
  shift
elif [[ "${1:-}" == "--test" ]]; then
  exec python3 -m unittest discover -s tests -v
fi

if [[ ! -f ui/dist/index.html || "$rebuild" == "1" || "${HUBLITE_REBUILD:-0}" == "1" ]]; then
  echo "HubLite: building UI…" >&2
  if command -v bun >/dev/null 2>&1; then
    (cd ui && ([ -d node_modules ] || bun install) && bun run build)
  elif command -v npm >/dev/null 2>&1; then
    (cd ui && ([ -d node_modules ] || npm install) && npm run build)
  else
    echo "HubLite: bun (https://bun.sh) or npm is required to build the UI." >&2
    exit 1
  fi
fi

exec python3 app/main.py "$@"
