#!/usr/bin/env bash
# Install or uninstall the HubLite desktop launcher for the current user.
set -euo pipefail
ROOT="$(dirname "$(readlink -f "$0")")"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_FILE="$APP_DIR/dev.hublite.app.desktop"

if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "$DESKTOP_FILE"
  echo "Removed $DESKTOP_FILE"
  exit 0
fi

mkdir -p "$APP_DIR"
sed "s|@INSTALL_DIR@|$ROOT|g" "$ROOT/packaging/dev.hublite.app.desktop" > "$DESKTOP_FILE"
chmod +x "$ROOT/run.sh"
echo "Installed desktop launcher at $DESKTOP_FILE"
