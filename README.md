# catfeeder-app

FastAPI serves the feeder controls under `/cat-feeder/` and
keeps a SQLite history of web requests and device-reported feeds. A log entry
records a successful device response or a report from the feeder. It cannot
confirm that food reached the bowl.

## Production security

| Layer | Protection in production |
| --- | --- |
| Cloudflare Access | Google sign-in and an allowlist of individual email addresses protect the feeder path and its children. |
| nginx | Before proxying a request, nginx asks a separate service to verify the signed Access token. Only the verifier and nginx worker group have access to the verification socket. Direct requests without a valid token receive 403. |
| Web daemon | A dedicated system account runs the app with no Linux capabilities, hidden home directories, read-only application files, private temporary storage and a private database directory. |
| Local network | systemd denies IP traffic except loopback and the feeder address. The device reports physical button presses directly to port 8000 without a browser login. |

Keep port 8000 off the public Internet. Requests to that port skip both
Cloudflare and nginx. The network rule trusts the device address and local
processes. The verifier fetches signing keys independently so the daemon
needs no Internet access.

See [Cloudflare Access at the origin](nginx/access/README.md) for policy
settings, installation, read-only checks and recovery. Keep credentials,
session cookies, tokens, account lists and live device settings out of Git
and issue reports.

### Service limits

The [web daemon drop-in](systemd/hardening/limits.conf) and the
[verifier unit](nginx/access/catfeeder-access.service) set these ceilings.
CPU quotas are percentages of one logical CPU. Tasks include threads.

| Service | Memory | CPU | Tasks |
| --- | ---: | ---: | ---: |
| Web daemon | 256 MiB | 50% | 64 |
| Access verifier | 128 MiB | 25% | 32 |

### Network restrictions

The [nftables rules](systemd/hardening/catfeeder.nft) allow the `catfeeder`
account to open IP connections only to the feeder on TCP port 80. The
daemon can still reply on port 8000 to nginx, the local timer and device
reports. Other users retain their existing network access.

The service loads `/etc/catfeeder-egress.nft` before each start. Keep the
file root-owned and writable only by root. Inspect the live table with
`sudo nft list table inet catfeeder_egress`. If a firewall reload removes
it, run `sudo nft -f /etc/catfeeder-egress.nft` to restore the restriction.

## Check the running service

Production runs as the non-login `catfeeder` account under the **system**
instance of systemd. The old per-user service is disabled. Run these checks
on the server without dispensing food or changing the log.

```bash
systemctl status nginx catfeeder-access catfeeder --no-pager
systemctl show catfeeder catfeeder-access -p Id -p MemoryMax -p CPUQuotaPerSecUSec -p TasksMax
journalctl -u catfeeder.service -n 30 --no-pager
curl -qfsS -o /dev/null http://127.0.0.1:8000/times
```

Never use `/feed`, `/log`, or the device URL as a health check. If a web
request times out, check the bowl before retrying. The motor may have run.

## One-time upgrade of installed services

**Production already has these restrictions.** For an existing installation
with both services running, use the [upgrade script](scripts/harden-system.sh)
from the repository root as the checkout owner. It expects the nginx worker
user and group `http`, a synced virtual environment, Go, nftables and
unprivileged user namespaces.

1. Run `bash scripts/harden-system.sh --check`. It builds the verifier and
   tests a web command, a button report and outbound denials in an isolated
   network namespace with a mock device and temporary database.
2. Run `bash scripts/harden-system.sh --apply` once with sudo available.
   The script backs up the verifier binary and unit, installs the firewall
   rules and service limits, and restarts only the verifier. Web requests
   may fail briefly. The app, firmware and live database stay in place.
3. Check the services above and confirm an allowed account can view the
   history. The script attempts to restore the previous settings if its
   post-install checks fail.

To undo this upgrade before any subsequent service changes, run
`bash scripts/harden-system.sh --rollback`. It restores the verifier from
`/var/backups/catfeeder-before-hardening` and removes the daemon drop-in
and dedicated nftables table. This also removes the new restrictions.

## API in this checkout

**The production daemon and firmware still use GET for feed commands and
device reports.** The POST routes, duplicate suppression, browser protections
and device report checks below require a coordinated upgrade. Installing
the Access verifier leaves both the daemon and firmware unchanged.

Routes are relative to `/cat-feeder/` on nginx or `/` on the local daemon.

| Route | Effect |
| --- | --- |
| `GET /` | Show the controls and history. |
| `GET /times` | Read the last 30 days of records, newest first. |
| `POST /feed` | **Run the feeder.** Save a timestamp when the device returns HTTP 200. |
| `POST /log` | **Device only.** Add a button or scheduled feed record over the LAN. |

### Feed commands

Deploy this version together with the matching ESP32 firmware and refresh
the browser page. Older clients use GET and cannot trigger the new endpoint.
If the optional user timer is installed, update its service file as well.

Each button press or timer invocation generates a new UUID v4. Send it in
a single `Idempotency-Key` header. The daemon forwards it to the device's
`POST /feed` without redirecting or automatically retrying. The device caches
the last 16 command results in RAM. The single web worker remembers its
last 16 logged IDs to avoid duplicate rows. Neither cache survives a restart.
A second click is a **new** command, even after a timeout.

### Browser security

Public feed requests must carry a single HTTPS `Origin` matching the public
host configured in `catfeeder/app.py`. Preserve the public Host in nginx.
Direct loopback requests use the local HTTP origin, including the port.
The optional timer supplies it explicitly. A missing or mismatched origin
returns 403 before the daemon contacts the motor. Origin checks protect
browser requests but do not authenticate callers.

The page loads scripts and styles from its own origin and cannot be framed.
Page and API responses use `Cache-Control: no-store`. Static assets keep
their normal caching behavior. The interactive API documentation is disabled
because its external scripts would violate the content security policy.

### Device reports

Update the ESP32 and daemon together. The device sends an empty `POST /log`
directly to port 8000. Old firmware using GET will no longer record local feeds.
The daemon checks the TCP peer against the IPv4 address in `ENDPOINT` and
rejects browser origins and forwarding headers. This is an IP restriction,
not device authentication.

When deploying to an existing host, add `--no-proxy-headers` to Uvicorn's
installed unit as in the template. Include [the nginx rules](nginx/catfeeder-log.conf)
in the public server block next to `location /cat-feeder/`. Validate with
`nginx -t` before reloading. The daemon installer leaves nginx unchanged.

SQLite retains all records by default. To limit growth, back up the database
and set `Environment=FEED_RETENTION_DAYS=90` (example) in a systemd service
override. The minimum is 30 days. With this option each new record removes
older entries outside the chosen window. SQLite can reuse the freed pages.

## Production files and updates

| Path | Purpose |
| --- | --- |
| `/etc/systemd/system/catfeeder.service` | Installed [unit](systemd/system/catfeeder.service) with the device IPv4 address filled in |
| `/opt/catfeeder/` | Root-owned Python runtime, application and static files |
| `/opt/catfeeder/catfeeder/secret.py` | Device URL and database path derived from systemd's `STATE_DIRECTORY` |
| `/var/lib/catfeeder/feed_times.db` | Live database, writable by the service account |

If the feeder's DHCP reservation changes, update `ENDPOINT` in the installed
and local configurations, `IPAddressAllow` in the installed unit and the
destination in `/etc/catfeeder-egress.nft`. Keep the loopback entry for nginx.
Check the rules with `sudo nft --check -f /etc/catfeeder-egress.nft` before
reloading systemd and restarting the daemon.

Editing the checkout or restarting the service alone will not deploy a change.
For an application-only update, run the checks below, back up the live database
with SQLite's `.backup` command, and keep a copy of the installed files for
rollback. Install the changed modules and assets under `/opt/catfeeder` with
their existing ownership and permissions. Preserve the generated `secret.py`
and the live database. Update the asset versions in `static/index.html` when
changing cached JavaScript or CSS.

Run `sudo systemctl daemon-reload` if the unit changed, then
`sudo systemctl restart catfeeder.service` and repeat the read-only checks.
If the update fails, restore the previous application files and unit, then
reload and restart. The checkout's `feed_times.db` contains only pre-migration
history. Restoring it would discard newer records.

## Dependency audits

The [GitHub workflow](.github/workflows/security.yml) runs `uv audit --locked`
and `govulncheck` on the verifier source in parallel. It checks pull requests,
relevant pushes to main, manual runs and a daily schedule at 04:17 Korea time.
[Dependabot](.github/dependabot.yml) checks uv, Go modules and GitHub Actions
weekly and groups minor and patch updates by ecosystem. Review changes and
test before merging. Neither job deploys code.

The [host audit](systemd/audit/README.md) checks what is installed, including
the web daemon's separate Python runtime, the compiled Access verifier and
Arch Linux packages. Check both reports after an update. A clean lockfile
does not establish which versions are running on the host.

## Development and checks

Use uv-managed Python, Node.js for UI tests, Bash, jq and GNU coreutils for
audit tests, and systemd for the package check. In a fresh checkout, create
the Git-ignored `catfeeder/secret.py`.
This example uses a documentation-only IPv4 address.

```python
ENDPOINT = "http://192.0.2.1/"
DB_FILE = "feed_times.db"
```

```bash
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check catfeeder scripts/check-system.py
uv run --locked ty check catfeeder scripts/check-system.py
./scripts/install-system.sh --check
```

The last command builds a temporary runtime, verifies the unit template,
and exercises the web command and button log with a loopback mock and
temporary database. It does not install or restart a service.

## One-time migration from a user service

**Production has already migrated.** Only run this step on a host with an
active, enabled user service running from this checkout. Set the actual
device IPv4 URL first. The migration needs sudo, SQLite CLI and curl.
Run as the checkout owner from a terminal.

```bash
./scripts/install-system.sh
```

The [migration script](scripts/migrate-system.sh) creates the service account
and tests the sandbox with a mock feeder before stopping the user service.
It copies the SQLite database, verifies integrity and row counts, starts the
system service, checks `/times`, then disables the user service. If the switch
fails, it attempts to restart the user service. Inspect any installed files
and accounts before retrying. The script refuses to overwrite them.

The migration leaves the optional user timer unchanged. The legacy
`scripts/install.sh` enables daily feeding at 03:00. Avoid running it on a
migrated host. `scripts/uninstall.sh` manages only the legacy user units.
