#!/usr/bin/env bash
# Build Hotseat and install it into this machine's Decky Loader, then restart the loader.
# Decky's plugin folder is root-owned, so this asks for sudo.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="${DECKY_PLUGINS_DIR:-$HOME/homebrew/plugins}/Hotseat"

cd "$repo"
pnpm build

staging="$(mktemp -d)"
trap 'rm -rf "$staging"' EXIT
# mktemp makes the folder 0700; Decky reads plugins as the user, so open it up before copying.
chmod 755 "$staging"
cp -r dist main.py plugin.json package.json LICENSE py_modules bin "$staging/"
find "$staging" -name __pycache__ -type d -prune -exec rm -rf {} +

sudo rm -rf "$target"
sudo cp -r "$staging" "$target"
sudo systemctl restart plugin_loader
echo "Installed to $target and restarted Decky. Logs: ~/homebrew/logs/Hotseat/"
