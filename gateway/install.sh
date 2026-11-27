#!/usr/bin/env bash
# PC Remote - Raspberry Pi installer.  Run from this folder:  sudo bash install.sh
# Re-run any time to update. Use  sudo bash install.sh --reconfigure  to change passwords/PC details.
set -euo pipefail

DEST=/opt/pcremote
NOVNC_VERSION=v1.5.0
PORT=8080
HERE="$(cd "$(dirname "$0")" && pwd)"

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$1"; }

if [ "$(id -u)" -ne 0 ]; then echo "Please run with sudo:  sudo bash install.sh"; exit 1; fi

say "Installing packages"
apt-get update -qq
apt-get install -y -qq git python3 curl >/dev/null

say "Setting up Tailscale (gives you the free public link)"
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
if ! tailscale status >/dev/null 2>&1; then
  echo "Open the link below on your phone or PC and log in to Tailscale (free account):"
  tailscale up --hostname=pcremote
fi

say "Copying PC Remote to $DEST"
mkdir -p "$DEST/static"
rm -rf "$DEST/pcremote_gateway"
cp -r "$HERE/pcremote_gateway" "$DEST/"
find "$HERE/static" -maxdepth 1 -type f -exec cp {} "$DEST/static/" \;

if [ ! -f "$DEST/static/novnc/core/rfb.js" ]; then
  say "Downloading the screen viewer (noVNC $NOVNC_VERSION)"
  rm -rf "$DEST/static/novnc" /tmp/pcremote-novnc
  git clone -q --depth 1 --branch "$NOVNC_VERSION" https://github.com/novnc/noVNC.git /tmp/pcremote-novnc
  rm -rf /tmp/pcremote-novnc/.git
  mv /tmp/pcremote-novnc "$DEST/static/novnc"
fi

id pcremote >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin pcremote

if [ ! -f "$DEST/config.json" ] || [ "${1:-}" = "--reconfigure" ]; then
  say "Setup questions"
  (cd "$DEST" && python3 -m pcremote_gateway.setup --out "$DEST/config.json")
fi
chown -R root:root "$DEST"
chown pcremote "$DEST/config.json"
chmod 600 "$DEST/config.json"

say "Starting the gateway service"
cp "$HERE/pcremote-gateway.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable pcremote-gateway >/dev/null 2>&1
systemctl restart pcremote-gateway
sleep 2
systemctl is-active --quiet pcremote-gateway || { journalctl -u pcremote-gateway -n 20 --no-pager; exit 1; }

say "Publishing it with Tailscale Funnel"
tailscale funnel --bg "$PORT"

HOST="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
printf '\n\033[1;32mAll set!\033[0m  Your app address:  https://%s\n' "$HOST"
echo "(It can take up to 10 minutes to start working the first time.)"
