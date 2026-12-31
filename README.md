# catfeeder-app

FastAPI serves the [feeder controls](https://puppet.2501.dev/cat-feeder/) and
keeps a SQLite history of web requests and device-reported feeds. A log entry
records a successful device response or a report from the feeder. It cannot
confirm that food reached the bowl.

## Check the running service

Production runs as the non-login `catfeeder` account under the **system**
instance of systemd. The old per-user service is disabled. Run these checks
on the server without dispensing food or changing the log.

```bash
systemctl status catfeeder.service --no-pager
journalctl -u catfeeder.service -n 30 --no-pager
curl -fsS http://127.0.0.1:8000/times
```

nginx forwards `/cat-feeder/` to port 8000. The routes below are relative
to that public prefix or to the local server root.

| Route | Effect |
| --- | --- |
| `GET /` | Show the controls and history. |
| `GET /times` | Read the last 30 days of records, newest first. |
| `POST /feed` | **Run the feeder.** Save a timestamp when the device returns HTTP 200. |
| `POST /log` | **Device only.** Add a button or scheduled feed record over the LAN. |

Never use `/feed`, `/log`, or the device URL as a health check. If a web
request times out, check the bowl before retrying. The motor may have run.

## Feed commands

Deploy this version together with the matching ESP32 firmware and refresh
the browser page. Older clients use GET and cannot trigger the new endpoint.
If the optional user timer is installed, update its service file as well.

Each button press or timer invocation generates a new UUID v4. Send it in
a single `Idempotency-Key` header. The daemon forwards it to the device's
`POST /feed` without redirecting or automatically retrying. The device caches
the last 16 command results in RAM. The single web worker remembers its
last 16 logged IDs to avoid duplicate rows. Neither cache survives a restart.
A second click is a **new** command, even after a timeout.

## Browser security

Public feed requests must carry a single `Origin: https://puppet.2501.dev`
and the matching Host. Preserve the public Host in nginx. Direct loopback
requests use the local HTTP origin, including the port. The optional timer
unit supplies it explicitly. A missing or mismatched origin returns 403
before the daemon contacts the motor. Origin checks protect browser requests
but do not authenticate callers.

The page loads scripts and styles from its own origin and cannot be framed.
Page and API responses use `Cache-Control: no-store`. Static assets keep
their normal caching behavior. The interactive API documentation is disabled
because its external scripts would violate the content security policy.

## Device reports

Update the ESP32 and daemon together. The device sends an empty `POST /log`
directly to port 8000. Old firmware using GET will no longer record local feeds.
The daemon checks the TCP peer against the IPv4 address in `ENDPOINT` and
rejects browser origins and forwarding headers. This is an IP restriction,
not device authentication.

When deploying to an existing host, add `--no-proxy-headers` to Uvicorn's
installed unit as in the template. Include [the nginx rules](nginx/catfeeder-log.conf)
in the public server block next to `location /cat-feeder/`. Validate with
`nginx -t` before reloading. The installer does not modify nginx.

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

The sandbox hides home directories and makes the application read-only.
The IP allowlist permits loopback traffic for nginx and the feeder's IPv4
address for commands and incoming log requests. If the DHCP reservation
changes, update `ENDPOINT` in the installed and local configurations and
`IPAddressAllow` in the installed unit. Keep the loopback entry.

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

## Development and checks

Use uv-managed Python, Node.js for the UI tests, and systemd for the package
check. In a fresh checkout, create the Git-ignored `catfeeder/secret.py`.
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
