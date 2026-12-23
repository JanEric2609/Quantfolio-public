#!/bin/sh
# Install or upgrade Node.js 24 LTS from NodeSource (supported until April 2028).
# Node only builds the frontend; nothing runs on it, so the live site stays up.
# Run as root: on the web LXC (113), or on a single-node host.
# The next `quantfolio-update` rebuilds the frontend with it via `npm ci`.
set -e

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root." >&2
  exit 1
fi

TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
curl -fsSL https://deb.nodesource.com/setup_24.x -o "$TMP"
bash "$TMP"

apt-get install -y nodejs

echo
echo "==> Node/npm now:"
node --version
npm --version

case "$(node --version)" in
  v24.*) ;;
  *)
    echo "ERROR: expected Node 24. Check 'which -a node' and 'apt-cache policy nodejs'." >&2
    exit 1
    ;;
esac
