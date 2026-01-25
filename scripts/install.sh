#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"
SYSTEMD_DIR="$REPO_DIR/systemd"
USER_SYSTEMD_DIR="$HOME/.config/systemd/user"

mkdir -p "$USER_SYSTEMD_DIR"

echo "Installing systemd units..."
sed "s|@REPO_DIR@|$REPO_DIR|g" "$SYSTEMD_DIR/catfeeder.service" >"$USER_SYSTEMD_DIR/catfeeder.service"
cp "$SYSTEMD_DIR/catfeeder-feed.service" "$USER_SYSTEMD_DIR/"
cp "$SYSTEMD_DIR/catfeeder-feed.timer" "$USER_SYSTEMD_DIR/"

echo "Reloading systemd daemon..."
systemctl --user daemon-reload

echo "Enabling and starting services..."
systemctl --user enable --now catfeeder.service
systemctl --user enable --now catfeeder-feed.timer

echo "Done. Status:"
systemctl --user status catfeeder.service --no-pager || true
systemctl --user list-timers catfeeder-feed.timer --no-pager || true
