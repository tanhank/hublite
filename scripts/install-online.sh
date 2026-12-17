#!/usr/bin/env bash
# HubLite one-line Linux installer
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/tanhank/hublite/main/scripts/install-online.sh | bash
# Options (via env vars):
#   HUBLITE_REPO="owner/repo"      GitHub repository (default: tanhank/hublite)
#   HUBLITE_VERSION="v0.2.0-alpha.1"  Specific release tag (default: latest release or prerelease)
#   HUBLITE_INSTALL_DIR="$HOME/.local/bin"
# Uninstall:
#   curl -fsSL https://raw.githubusercontent.com/tanhank/hublite/main/scripts/install-online.sh | bash -s -- --uninstall
set -euo pipefail

REPO="${HUBLITE_REPO:-tanhank/hublite}"
VERSION="${HUBLITE_VERSION:-}"
BIN_DIR="${HUBLITE_INSTALL_DIR:-$HOME/.local/bin}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
BIN_PATH="$BIN_DIR/hublite"
DESKTOP_PATH="$APP_DIR/dev.hublite.app.desktop"
ICON_PATH="$ICON_DIR/dev.hublite.app.svg"

if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "$BIN_PATH" "$DESKTOP_PATH" "$ICON_PATH"
  echo "HubLite uninstalled."
  exit 0
fi

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "HubLite currently supports Linux only." >&2
  exit 1
fi

for cmd in curl python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: '$cmd' is required to install HubLite." >&2
    exit 1
  fi
done

resolve_version() {
  if [[ -n "$VERSION" ]]; then
    printf '%s\n' "$VERSION"
    return
  fi
  local tag=""
  # Try latest stable release first; fall back to newest prerelease (e.g. alpha)
  tag="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" 2>/dev/null \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("tag_name",""))' 2>/dev/null || true)"
  if [[ -z "$tag" ]]; then
    tag="$(curl -fsSL "https://api.github.com/repos/$REPO/releases?per_page=1" 2>/dev/null \
      | python3 -c 'import json,sys; arr=json.load(sys.stdin); print(arr[0].get("tag_name","") if arr else "")' 2>/dev/null || true)"
  fi
  if [[ -z "$tag" ]]; then
    echo "Error: could not find a published release in https://github.com/$REPO/releases" >&2
    exit 1
  fi
  printf '%s\n' "$tag"
}

TAG="$(resolve_version)"
BASE_URL="https://github.com/$REPO/releases/download/$TAG"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Installing HubLite $TAG from $REPO..."
curl -fsSL "$BASE_URL/hublite" -o "$TMP_DIR/hublite"
if curl -fsSL "$BASE_URL/SHA256SUMS.txt" -o "$TMP_DIR/SHA256SUMS.txt" 2>/dev/null; then
  if command -v sha256sum >/dev/null 2>&1; then
    (cd "$TMP_DIR" && grep '  hublite$' SHA256SUMS.txt | sha256sum -c - >/dev/null)
    echo "SHA256 checksum verified."
  fi
fi

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR"
install -m 755 "$TMP_DIR/hublite" "$BIN_PATH"

# Install icon (from repo raw URL; non-fatal if offline/custom)
curl -fsSL "https://raw.githubusercontent.com/$REPO/$TAG/assets/hublite.svg" -o "$ICON_PATH" 2>/dev/null || true

cat > "$DESKTOP_PATH" <<EOF
[Desktop Entry]
Type=Application
Name=HubLite
GenericName=GitHub Client
Comment=Lightweight GitHub client with local Git
Exec=$BIN_PATH %U
Icon=$ICON_PATH
Terminal=false
Categories=Development;RevisionControl;
Keywords=git;github;pull;request;issues;
StartupNotify=true
StartupWMClass=dev.hublite.app
EOF

echo "Installed: $BIN_PATH ($("$BIN_PATH" --version))"
echo "Desktop launcher: $DESKTOP_PATH"

# Check runtime system prerequisites
if ! python3 -c 'import gi, requests; gi.require_version("Gtk","3.0"); gi.require_version("WebKit2","4.1")' 2>/dev/null; then
  echo ""
  echo "Note: HubLite needs system GTK 3, WebKit2GTK 4.1, and python3-requests:"
  echo "  Ubuntu/Debian: sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 python3-requests git"
  echo "  Fedora:        sudo dnf install python3-gobject gtk3 webkit2gtk4.1 python3-requests git"
  echo "  Arch Linux:    sudo pacman -S python-gobject gtk3 webkit2gtk-4.1 python-requests git"
fi

if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
  echo ""
  echo "Add $BIN_DIR to your PATH to run 'hublite' from anywhere:"
  echo "  export PATH=\"$BIN_DIR:\$PATH\""
fi
