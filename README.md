# catfeeder-app

A simple web app for my automated cat feeder.

## Installation

```bash
uv sync
./scripts/install.sh
```

This installs user-level systemd units:
- `catfeeder.service` - Web server on port 8000
- `catfeeder-feed.timer` - Daily feeding at 03:00

## Uninstallation

```bash
./scripts/uninstall.sh
```
