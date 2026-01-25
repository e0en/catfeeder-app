#!/bin/bash
set -euo pipefail

USER_SYSTEMD_DIR="$HOME/.config/systemd/user"

echo "Stopping and disabling services..."
systemctl --user disable --now catfeeder-feed.timer || true
systemctl --user disable --now catfeeder.service || true

echo "Removing systemd units..."
rm -f "$USER_SYSTEMD_DIR/catfeeder.service"
rm -f "$USER_SYSTEMD_DIR/catfeeder-feed.service"
rm -f "$USER_SYSTEMD_DIR/catfeeder-feed.timer"

echo "Reloading systemd daemon..."
systemctl --user daemon-reload

echo "Done."
